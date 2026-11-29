export type MediaType = "movie" | "tv";

export interface User {
  id: number;
  email: string;
  display_name: string;
  is_admin: boolean;
  is_guest: boolean;
  bio: string;
  region: string;
  avatar_url: string | null;
  onboarding_completed: boolean;
  created_at: string;
}

export interface TitleState {
  rating: number | null;
  reaction: "loved" | "liked" | "okay" | "disliked" | null;
  interest: "not_interested" | "hidden" | null;
  steer: "more_like_this" | "less_like_this" | null;
  favorite: boolean;
  watchlist: boolean;
  status: ViewingStatus | null;
  watch_count: number;
}

export type ViewingStatus =
  | "watching"
  | "watched"
  | "completed"
  | "on_hold"
  | "dropped"
  | "rewatching";

export interface FullTitleState extends TitleState {
  note: string;
  review: {
    body: string;
    is_public: boolean;
    contains_spoilers: boolean;
    updated_at: string;
  } | null;
  viewings: { id: number; watched_on: string }[];
  feedback_explanations: Record<string, string>;
  list_ids: number[];
}

export interface Explanation {
  kind: string;
  text: string;
  weight: number;
  evidence: Record<string, unknown>;
}

export interface TitleCard {
  id: number;
  media_type: MediaType;
  title: string;
  original_title: string | null;
  year: number | null;
  release_date: string | null;
  poster_url: string | null;
  backdrop_url: string | null;
  vote_average: number | null;
  vote_count: number | null;
  rating_source: string | null;
  genres: string[];
  original_language: string | null;
  language_name: string | null;
  runtime_minutes: number | null;
  number_of_seasons: number | null;
  number_of_episodes: number | null;
  status: string | null;
  certification: string | null;
  overview: string;
  match: number | null;
  explanations: Explanation[];
  is_exploration: boolean;
  state: TitleState;
  matched?: string[];
  roles?: string[];
}

export interface PersonRef {
  id: number;
  name: string;
  profile_url: string | null;
  jobs?: string[];
  character?: string;
}

export interface EpisodeRef {
  id: number;
  season_number: number;
  episode_number: number;
  name: string;
}

export interface Progress {
  watched_episode_ids: number[];
  watched_episodes: number;
  watched_aired_episodes: number;
  aired_episodes: number;
  total_episodes: number;
  percent: number;
  seasons_watched: Record<string, number>;
  all_seasons_loaded: boolean;
  last_watched: EpisodeRef | null;
  next_episode: EpisodeRef | null;
}

export interface SeasonSummary {
  season_number: number;
  name: string;
  overview: string;
  air_date: string | null;
  episode_count: number | null;
  poster_url: string | null;
}

export interface Episode {
  id: number;
  episode_number: number;
  name: string;
  overview: string;
  air_date: string | null;
  runtime_minutes: number | null;
  still_url: string | null;
  vote_average: number | null;
  watched: boolean;
}

export interface Season extends SeasonSummary {
  episodes: Episode[];
}

export interface TitleDetail extends Omit<TitleCard, "match" | "explanations" | "state"> {
  tagline: string | null;
  countries: { code: string; name: string }[];
  imdb_rating: number | null;
  imdb_votes: number | null;
  homepage: string | null;
  directors: PersonRef[];
  writers: PersonRef[];
  creators: PersonRef[];
  crew: PersonRef[];
  cast: PersonRef[];
  companies: { name: string; logo_url: string | null; country: string | null }[];
  networks: { name: string; logo_url: string | null }[];
  keywords: string[];
  videos: { site: string; key: string; name: string; type: string; official: boolean }[];
  external_ids: Record<string, string>;
  primary_provider: string;
  details_fetched_at: string | null;
  movie: {
    budget: number | null;
    revenue: number | null;
    collection_id: string | null;
    collection_name: string | null;
  } | null;
  tv: {
    first_air_date: string | null;
    last_air_date: string | null;
    next_episode_date: string | null;
    episode_runtime: number | null;
    in_production: boolean | null;
    series_type: string | null;
  } | null;
  seasons: SeasonSummary[];
  state: FullTitleState;
  progress?: Progress;
  attribution: string[];
  warning: string | null;
}

export interface TitleMatch {
  match: number | null;
  explanations: Explanation[];
  components: Record<string, number>;
  weights: Record<string, number>;
  traits: { id: string; label: string; score: number; evidence: string[]; affinity: number }[];
  characteristics: Characteristic[];
  note: string;
}

export interface Characteristic {
  key: string;
  label: string;
  affinity: number;
}

export type SentimentLabel =
  | "very_negative"
  | "negative"
  | "mixed"
  | "positive"
  | "very_positive";

export interface AspectSummary {
  aspect: string;
  label_name: string;
  label: SentimentLabel;
  score: number;
  review_count: number;
  positive_pct: number;
  negative_pct: number;
  best_snippet: string | null;
  worst_snippet: string | null;
}

export interface Theme {
  term: string;
  reviews: number;
}

export interface Sentiment {
  status: "ok" | "no_reviews" | "unavailable";
  reason?: string;
  total_reviews?: number;
  analyzed_reviews: number;
  excluded_reviews: number;
  uncertain_reviews: number;
  overall_label: SentimentLabel | null;
  mean_score: number | null;
  positive_pct: number;
  mixed_pct: number;
  negative_pct: number;
  distribution: Record<SentimentLabel, number>;
  aspects: AspectSummary[];
  most_praised: string[];
  most_criticized: string[];
  praise_themes: Theme[];
  complaint_themes: Theme[];
  discussion_themes: Theme[];
  emotional_tone: { tone: string; reviews: number }[];
  expectations: { text: string; score: number }[];
  sources: Record<string, number>;
  small_sample: boolean;
  model?: { name: string; backend: string; metrics: Record<string, any> };
}

export interface Review {
  id: string;
  source: string;
  author: string;
  content: string;
  is_own: boolean;
  is_public: boolean;
  contains_spoilers: boolean;
  url: string | null;
  rating: number | null;
  published_at: string | null;
  sentiment: {
    label: SentimentLabel | null;
    score: number | null;
    confidence: number | null;
    uncertain: boolean;
    reason: string | null;
    language: string;
  } | null;
}

export interface Section {
  id: string;
  title: string;
  subtitle: string;
  items: TitleCard[];
}

export interface HomeData {
  hero: TitleCard | null;
  sections: Section[];
  profile: { maturity: number; signals: number; has_evidence: boolean };
  catalog_size: number;
}

export interface Paged {
  items: TitleCard[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface FacetOption {
  value: string;
  label: string;
  count: number;
}

export interface Facets {
  genres: FacetOption[];
  languages: FacetOption[];
  countries: FacetOption[];
  certifications: FacetOption[];
  streaming_providers: FacetOption[];
  streaming_regions: Option[];
  year_min: number | null;
  year_max: number | null;
}

export interface Option {
  value: string;
  label: string;
}

export interface PreferenceOptions {
  genres: Option[];
  languages: Option[];
  countries: Option[];
  eras: Option[];
  content_types: Option[];
  runtimes: Option[];
  series: Option[];
  style_questions: { id: string; question: string }[];
  traits: Option[];
}

export interface Preferences {
  content_type: "movie" | "tv" | "both";
  genres: Record<string, number>;
  languages: string[];
  countries: string[];
  eras: string[];
  runtime_preferences: string[];
  series_preferences: string[];
  style: Record<string, number>;
  trait_overrides: Record<string, "confirmed" | "rejected">;
  taste_description: string;
  region: string;
  loved_titles: TitleCard[];
  disliked_titles: TitleCard[];
  onboarding_completed: boolean;
}

export interface Affinity {
  key: string;
  label: string;
  affinity: number;
  titles: number;
  stated: boolean;
}

export interface AffinityGroup {
  liked: Affinity[];
  disliked: Affinity[];
}

export interface TraitPattern {
  id: string;
  label: string;
  status: "inferred" | "confirmed" | "rejected";
  direction: "likes" | "dislikes" | "none";
  strength: number;
  basis: string[];
  liked_titles: string[];
  disliked_titles: string[];
}

export interface Stats {
  movies_watched: number;
  series_completed: number;
  series_tracked: number;
  episodes_watched: number;
  minutes_watched: number;
  ratings_count: number;
  average_rating: number | null;
  rating_distribution: { rating: number; count: number }[];
  watchlist: number;
  favorites: number;
  reviews: number;
  monthly_viewings: { month: string; viewings: number }[];
  most_rewatched: { id: number; title: string; times: number }[];
}

export interface Taste {
  summary: string;
  updated_at: string | null;
  maturity: number;
  signals: number;
  explicit_preferences: number;
  genres: AffinityGroup;
  languages: AffinityGroup;
  countries: AffinityGroup;
  decades: AffinityGroup;
  actors: AffinityGroup;
  directors: AffinityGroup;
  writers: AffinityGroup;
  keywords: AffinityGroup;
  runtime: AffinityGroup;
  series: AffinityGroup;
  certifications: AffinityGroup;
  traits: TraitPattern[];
  available_traits: Option[];
  stats: Stats;
}

export interface Evolution {
  granularity: string | null;
  periods: {
    period: string;
    titles: number;
    genres: Record<string, number>;
    traits: Record<string, number>;
  }[];
  snapshots: { at: string; signals: number }[];
}

export interface Rate {
  shown: number;
  accepted: number;
  rejected: number;
  acceptance_rate: number | null;
  positive_share_of_responses: number | null;
}

export interface Performance {
  overall: Rate;
  by_section: Record<string, Rate>;
  exploration: Rate;
  hidden_gems: Rate;
  catalog_coverage: number;
  feedback: Record<string, number>;
  model: {
    weights: Record<string, number>;
    configured_weights: Record<string, number>;
    collaborative_available: boolean;
    collaborative_reason: string;
    embedding_model: string;
    embedding_backend: string;
    catalog_size: number;
    calibration: { fitted: boolean; samples_available: number; samples_required: number };
  };
  offline_evaluation: {
    created_at: string;
    dataset: string;
    k: number;
    metrics: {
      status: string;
      eligible_users: number;
      requirement?: string;
      systems: Record<string, Record<string, number>>;
    };
  } | null;
}

export interface ProviderStatus {
  name: string;
  label: string;
  configured: boolean;
  requires_key: boolean;
  media_types: string[];
  attribution: string;
  homepage: string;
  last_error: string | null;
  last_success_at: string | null;
}

export interface SystemStatus {
  catalog: { movies: number; tv: number; provider_reviews: number };
  providers: ProviderStatus[];
  ml: {
    embeddings: { active_backend: string | null; model: string | null; fallback_reason: string | null };
    sentiment: { active_backend: string | null; model: string | null; last_used: string | null };
  };
  database: string;
  background_jobs: boolean;
  is_admin: boolean;
  jobs: { id: number; type: string; status: string; created_at: string; error: string | null }[];
  sync_logs: { provider: string; operation: string; status: string; items: number; message: string; at: string }[];
}

export interface HistoryEntry extends TitleCard {
  date_added: string;
  last_activity: string;
  viewings: { id: number; watched_on: string }[];
  review: string | null;
  progress: Omit<Progress, "watched_episode_ids"> | null;
}

export interface CustomList {
  id: number;
  name: string;
  description: string;
  count: number;
  updated_at: string;
  posters: (string | null)[];
  items?: TitleCard[];
}

export interface ComparisonItem extends TitleCard {
  components: Record<string, number>;
  traits: TitleMatch["traits"];
  cast: string[];
  directors: string[];
  countries: string[];
  popularity_percentile: number;
  imdb_rating: number | null;
  sentiment: Partial<Sentiment> | null;
}
