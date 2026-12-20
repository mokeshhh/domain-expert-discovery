import express from 'express';
import axios from 'axios';
import Expert from '../models/Expert.js';

const router = express.Router();

const AGENT_URL = process.env.AGENT_URL || 'http://localhost:8000';
const FIREWORKS_MODEL = process.env.LLM_MODEL || 'accounts/fireworks/models/deepseek-v4p1-flash-1214';

const seekerKeywords = ['expert', 'experts', 'profiles', 'people', 'talent', 'developers', 'find', 'show'];
const stopWords = [
  'i', 'need', 'want', 'the', 'is', 'to', 'please', 'get', 'here', 'me', 'require',
  'could', 'would', 'can', 'tell', 'a', 'an', 'of', 'for', 'with', 'on', 'at', 'and', 'in'
];

function extractKeywords(text) {
  return text
    .split(/\s+/)
    .filter(word => word && !stopWords.includes(word) && !seekerKeywords.includes(word));
}

function cleanThink(text) {
  return (text || '').replace(/<think>[\s\S]*?<\/think>/g, '').trim();
}

async function callFireworks(messages, maxTokens, temperature) {
  const r = await axios.post(
    'https://api.fireworks.ai/inference/v1/chat/completions',
    { model: FIREWORKS_MODEL, max_tokens: maxTokens, temperature, messages },
    { headers: { Authorization: `Bearer ${process.env.FIREWORKS_API_KEY}`, 'Content-Type': 'application/json' } }
  );
  return cleanThink(r.data.choices[0].message.content);
}

// Old logic, kept as a fallback (and for roadmap requests)
async function legacyAnswer(lastUserMessage, originalInput) {
  const keywords = extractKeywords(originalInput);

  let experts = [];
  if (keywords.length > 0) {
    const orQueries = keywords.map(kw => ({
      $or: [
        { domain: new RegExp(kw, 'i') },
        { about: new RegExp(kw, 'i') },
        { name: new RegExp(kw, 'i') },
        { location: new RegExp(kw, 'i') }
      ]
    }));
    // only permanent experts here, never another user's temporary ones
    experts = await Expert.find({ $and: [{ $or: orQueries }, { isTemporary: { $ne: true } }] })
      .limit(10)
      .lean();
  }

  const roadmapTriggers = ['roadmap', 'plan', 'strategy', 'path', 'steps'];
  const isRoadmapRequest =
    roadmapTriggers.some(t => originalInput.includes(t)) && originalInput.split(/\s+/).length > 2;

  if (isRoadmapRequest) {
    const roadmapPrompt = {
      role: 'system',
      content: `You are a technical consultant. Create a 5-step roadmap for ${keywords.join(' ')} project.
        Mention that we have ${experts.length} experts in our database who specialize in these areas.
        Ask the user if they want to view details for these experts.`
    };
    const ai = await callFireworks([roadmapPrompt, lastUserMessage], 600, 0.4);
    return { ai, experts };
  }

  const promptContent = `
    You are the assistant for the "Domain Expert Discovery" platform.
    INTERNAL DATABASE CONTEXT: We found ${experts.length} matching profiles for "${keywords.join(' ')}".

    INSTRUCTIONS:
    - If experts > 0: Explain the tech briefly and say "I found these expert profiles for you below."
    - If experts == 0: Explain the tech but admit we don't have matching experts yet. Suggest checking the [Experts page](/experts).
    - Stay concise (3-4 lines). Do not mention external sites.
    `;
  const ai = await callFireworks([{ role: 'system', content: promptContent }, lastUserMessage], 300, 0.3);
  return { ai, experts };
}

function getIds(req) {
  const sessionId = req.body.sessionId || req.headers['x-session-id'] || 'none';
  const threadId = req.body.threadId || (sessionId !== 'none' ? sessionId : 'default');
  return { sessionId, threadId };
}

router.post('/', async (req, res) => {
  try {
    const userMessages = req.body.messages;
    const lastUserMessage = userMessages.slice(-1)[0];
    const originalInput = lastUserMessage.content.trim().toLowerCase();

    // 1. Greetings (instant, no AI needed)
    const greetings = [
      'hi', 'hello', 'hey', 'good morning', 'morning', 'good afternoon',
      'afternoon', 'good evening', 'evening', 'good night'
    ];
    if (greetings.some(greet => originalInput === greet || originalInput.startsWith(greet + ' '))) {
      return res.json({
        ai: "Hello! I am your assistant for Domain Expert Discovery. How can I help you find an expert today?",
        experts: []
      });
    }

    // 2. Feature navigation shortcuts
    const contactTriggers = ['contact', 'support', 'help', 'mail'];
    const wishlistTriggers = ['wishlist', 'saved', 'favorites'];
    if (contactTriggers.some(t => originalInput.includes(t))) {
      return res.json({ ai: "You can reach our support team via the **[Contact page](/contact)**.", experts: [] });
    }
    if (wishlistTriggers.some(t => originalInput.includes(t))) {
      return res.json({ ai: "Manage your favorites on your **[Wishlist](/dashboard)** page.", experts: [] });
    }

    // 3. Roadmap requests stay on the old logic
    const roadmapTriggers = ['roadmap', 'plan', 'strategy', 'path', 'steps'];
    const isRoadmap =
      roadmapTriggers.some(t => originalInput.includes(t)) && originalInput.split(/\s+/).length > 2;
    if (isRoadmap) {
      return res.json(await legacyAnswer(lastUserMessage, originalInput));
    }

    // 4. Everything else goes to the LangGraph agent
    const { sessionId, threadId } = getIds(req);
    try {
      const r = await axios.post(
        `${AGENT_URL}/chat`,
        { thread_id: threadId, message: lastUserMessage.content, session_id: sessionId },
        { timeout: 150000 } // live scrape can take a while
      );
      return res.json(r.data); // { ai, experts, pending_approval }
    } catch (agentErr) {
      console.error('Agent unavailable, using fallback:', agentErr.message);
      return res.json(await legacyAnswer(lastUserMessage, originalInput));
    }
  } catch (error) {
    console.error('Chat API error:', error);
    res.status(500).json({ error: 'Server error' });
  }
});

// Approve / reject a sensitive action (used later by the approve/reject buttons)
router.post('/resume', async (req, res) => {
  try {
    const { sessionId, threadId } = getIds(req);
    const r = await axios.post(
      `${AGENT_URL}/resume`,
      { thread_id: threadId, session_id: sessionId, type: req.body.type || 'reject' },
      { timeout: 60000 }
    );
    res.json(r.data);
  } catch (error) {
    console.error('Resume error:', error.message);
    res.status(502).json({ error: 'Agent unavailable' });
  }
});

export default router;