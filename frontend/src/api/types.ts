/**
 * Types mirroring the backend response models.
 *
 * Kept in one file so a change to the API surface has a single place to land;
 * with more time these would be generated from the OpenAPI schema instead.
 */

export interface User {
  id: string;
  name: string;
  email: string;
  referral_code: string;
  created_at: string;
}

export interface UserSummary {
  id: string;
  name: string;
  email: string;
  created_at: string;
}

export interface UserProfile {
  user: User;
  referral_link: string;
  balance: number;
  total_earned: number;
  successful_referrals: number;
  invited_by: UserSummary | null;
}

export interface ReferralCodeInfo {
  code: string;
  valid: boolean;
  inviter_name: string;
  reward_credits: number;
}

export interface ReferralItem {
  id: string;
  invitee: UserSummary;
  referral_code: string;
  created_at: string;
}

export type CreditReason =
  | 'REFERRAL_BONUS'
  | 'SIGNUP_BONUS'
  | 'MANUAL_ADJUSTMENT'
  | 'SPEND';

export interface CreditTransaction {
  id: string;
  amount: number;
  balance_after: number;
  reason: CreditReason;
  description: string | null;
  created_at: string;
}

export interface AcceptReferralResult {
  invitee: User;
  inviter: UserSummary;
  referral_id: string;
  credits_awarded_to_inviter: number;
  inviter_balance: number;
  credits_awarded_to_invitee: number;
  invitee_referral_link: string;
}

export interface PageMeta {
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
  has_next: boolean;
}

export interface Page<T> {
  items: T[];
  meta: PageMeta;
}

export interface PlatformStats {
  total_users: number;
  total_referrals: number;
  total_credits_issued: number;
  reward_per_referral: number;
}

export interface LeaderboardEntry {
  user_id: string;
  name: string;
  successful_referrals: number;
  total_earned: number;
}
