/**
 * L402 API Client Types
 */

export interface PaymentResult {
  preimage: string;
  paymentHash: string;
  amountMsat: number;
  feeMsat: number;
}

export interface L402Challenge {
  macaroon: string;
  invoice: string;
  priceMsat: number;
  ttl: number;
  requestHash: string;
}

export interface L402Token {
  macaroon: string;
  preimage: string;
}

export interface WalletInfo {
  type: string;
  [key: string]: any;
}

export interface IndubitablyBoltIngressConfig {
  baseUrl: string;
  wallet: WalletAdapter;
  maxFeeMsat?: number;
  timeoutMs?: number;
  autoPay?: boolean;
  onInvoice?: (invoice: string, amountMsat: number) => void;
  onPaymentStart?: (invoice: string) => void;
  onPaymentSuccess?: (result: PaymentResult) => void;
  onPaymentFailure?: (error: Error) => void;
  onRetry?: (url: string) => void;
}

// Deprecated alias for compatibility
export type L402ClientConfig = IndubitablyBoltIngressConfig;

export interface RequestConfig {
  headers?: Record<string, string>;
  params?: Record<string, any>;
  data?: any;
  timeout?: number;
}

export abstract class WalletAdapter {
  abstract payInvoice(
    invoice: string,
    maxFeeMsat?: number,
    timeoutMs?: number
  ): Promise<PaymentResult>;

  abstract getInfo(): Promise<WalletInfo>;
}

export class L402Error extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'L402Error';
  }
}

export class PaymentError extends L402Error {
  constructor(message: string) {
    super(message);
    this.name = 'PaymentError';
  }
}

export class WalletError extends L402Error {
  constructor(message: string) {
    super(message);
    this.name = 'WalletError';
  }
}

export class AuthenticationError extends L402Error {
  constructor(message: string) {
    super(message);
    this.name = 'AuthenticationError';
  }
}
