import mongoose from 'mongoose';

const ExpertSchema = new mongoose.Schema({
  // From Wikipedia scraper
  name: { type: String, required: true },
  domain: { type: String },
  skills: { type: [String] },
  rating: { type: Number },
  projects: { type: Number },
  about: { type: String },
  avatar: { type: String },

  // From GitHub scraper
  username: { type: String },
  bio: { type: String },
  location: { type: String },
  profile_url: { type: String },

  // New LinkedIn field
  linkedin_url: { type: String },
  has_linkedin: { type: Boolean, default: false },

  // Scraper extras
  score: { type: Number },
  scraped_at: { type: Date },

  // Session-private live-scrape results
  isTemporary: { type: Boolean, default: false },
  sessionId: { type: String, default: null }
});

const Expert = mongoose.model('Expert', ExpertSchema);
export default Expert;
