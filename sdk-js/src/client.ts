/**
 * L402 HTTP Client with automatic payment handling
 */

import axios, { AxiosInstance, AxiosResponse, AxiosRequestConfig } from 'axios';
// Simple UUID v4 generator (avoiding external dependency)
function uuidv4(): string {
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function(c) {
    const r = Math.random() * 16 | 0;
    const v = c === 'x' ? r : (r & 0x3 | 0x8);
    return v.toString(16);
  });
}
import {
  IndubitablyBoltIngressConfig,
  L402Challenge,
  L402Token,
  PaymentResult,
  RequestConfig,
  WalletAdapter,
  L402Error,
  PaymentError,
  AuthenticationError,
} from './types';

export class IndubitablyBoltIngress {
  private baseUrl: string;
  private wallet: WalletAdapter;
  private maxFeeMsat?: number;
  private timeoutMs: number;
  private autoPay: boolean;
  private client: AxiosInstance;
  private tokens: Map<string, L402Token> = new Map();

  // Event callbacks
  private onInvoice?: (invoice: string, amountMsat: number) => void;
  private onPaymentStart?: (invoice: string) => void;
  private onPaymentSuccess?: (result: PaymentResult) => void;
  private onPaymentFailure?: (error: Error) => void;
  private onRetry?: (url: string) => void;

  constructor(config: IndubitablyBoltIngressConfig) {
    this.baseUrl = config.baseUrl.replace(/\/$/, '');
    this.wallet = config.wallet;
    this.maxFeeMsat = config.maxFeeMsat;
    this.timeoutMs = config.timeoutMs || 30000;
    this.autoPay = config.autoPay !== false;

    // Set callbacks
    this.onInvoice = config.onInvoice;
    this.onPaymentStart = config.onPaymentStart;
    this.onPaymentSuccess = config.onPaymentSuccess;
    this.onPaymentFailure = config.onPaymentFailure;
    this.onRetry = config.onRetry;

    // Create axios instance
    this.client = axios.create({
      baseURL: this.baseUrl,
      timeout: this.timeoutMs,
    });
  }

  private parseL402Challenge(wwwAuthenticate: string): L402Challenge {
    if (!wwwAuthenticate.startsWith('L402 ')) {
      throw new AuthenticationError('Invalid L402 challenge format');
    }

    const challengeStr = wwwAuthenticate.slice(5); // Remove "L402 " prefix
    const params: Record<string, any> = {};

    // Extract quoted parameters
    const quotedMatches = challengeStr.matchAll(/(\w+)="([^"]*)"/g);
    for (const match of quotedMatches) {
      params[match[1]] = match[2];
    }

    // Extract numeric parameters
    const numericMatches = challengeStr.matchAll(/(\w+)=(\d+)/g);
    for (const match of numericMatches) {
      params[match[1]] = parseInt(match[2]);
    }

    // Validate required parameters
    const required = ['macaroon', 'invoice', 'price_msat', 'ttl', 'request_hash'];
    for (const param of required) {
      if (!(param in params)) {
        throw new AuthenticationError(`Missing required parameter: ${param}`);
      }
    }

    return {
      macaroon: params.macaroon,
      invoice: params.invoice,
      priceMsat: params.price_msat,
      ttl: params.ttl,
      requestHash: params.request_hash,
    };
  }

  private async handle402Response(
    response: AxiosResponse,
    requestUrl: string
  ): Promise<L402Token> {
    const wwwAuthenticate = response.headers['www-authenticate'];
    if (!wwwAuthenticate) {
      throw new AuthenticationError('402 response missing WWW-Authenticate header');
    }

    // Parse challenge
    const challenge = this.parseL402Challenge(wwwAuthenticate);

    // Fire invoice callback
    if (this.onInvoice) {
      this.onInvoice(challenge.invoice, challenge.priceMsat);
    }

    if (!this.autoPay) {
      throw new PaymentError('Auto-pay disabled, manual payment required');
    }

    // Check fee limit
    if (this.maxFeeMsat && challenge.priceMsat > this.maxFeeMsat) {
      throw new PaymentError(
        `Price ${challenge.priceMsat} msat exceeds max fee ${this.maxFeeMsat} msat`
      );
    }

    // Fire payment start callback
    if (this.onPaymentStart) {
      this.onPaymentStart(challenge.invoice);
    }

    try {
      // Pay the invoice
      const paymentResult = await this.wallet.payInvoice(
        challenge.invoice,
        this.maxFeeMsat,
        this.timeoutMs
      );

      // Fire payment success callback
      if (this.onPaymentSuccess) {
        this.onPaymentSuccess(paymentResult);
      }

      // Create L402 token
      const token: L402Token = {
        macaroon: challenge.macaroon,
        preimage: paymentResult.preimage,
      };

      // Store token for future use (keyed by request hash)
      this.tokens.set(challenge.requestHash, token);

      return token;
    } catch (error) {
      // Fire payment failure callback
      if (this.onPaymentFailure) {
        this.onPaymentFailure(error as Error);
      }
      throw error;
    }
  }

  private tokenToHeaderValue(token: L402Token): string {
    return `L402 ${token.macaroon}:${token.preimage}`;
  }

  private async makeRequest(
    method: string,
    url: string,
    config: RequestConfig = {}
  ): Promise<AxiosResponse> {
    const fullUrl = url.startsWith('http') ? url : `${this.baseUrl}${url}`;
    const headers = { ...config.headers };

    // Add idempotency key if not present
    if (!headers['Idempotency-Key']) {
      headers['Idempotency-Key'] = uuidv4();
    }

    const axiosConfig: AxiosRequestConfig = {
      method: method.toLowerCase() as any,
      url: fullUrl,
      headers,
      params: config.params,
      data: config.data,
      timeout: config.timeout || this.timeoutMs,
    };

    // First attempt
    try {
      const response = await this.client.request(axiosConfig);
      return response;
    } catch (error) {
      if (axios.isAxiosError(error) && error.response?.status === 402) {
        try {
          // Get payment token
          const token = await this.handle402Response(error.response, fullUrl);

          // Add authorization header
          axiosConfig.headers = {
            ...axiosConfig.headers,
            Authorization: this.tokenToHeaderValue(token),
          };

          // Fire retry callback
          if (this.onRetry) {
            this.onRetry(fullUrl);
          }

          // Retry request with payment
          const response = await this.client.request(axiosConfig);
          return response;
        } catch (paymentError) {
          throw new PaymentError(`Failed to handle L402 payment: ${paymentError}`);
        }
      }
      throw error;
    }
  }

  async get(url: string, config: RequestConfig = {}): Promise<AxiosResponse> {
    return this.makeRequest('GET', url, config);
  }

  async post(url: string, config: RequestConfig = {}): Promise<AxiosResponse> {
    return this.makeRequest('POST', url, config);
  }

  async put(url: string, config: RequestConfig = {}): Promise<AxiosResponse> {
    return this.makeRequest('PUT', url, config);
  }

  async delete(url: string, config: RequestConfig = {}): Promise<AxiosResponse> {
    return this.makeRequest('DELETE', url, config);
  }

  async patch(url: string, config: RequestConfig = {}): Promise<AxiosResponse> {
    return this.makeRequest('PATCH', url, config);
  }

  getStoredTokens(): Map<string, L402Token> {
    return new Map(this.tokens);
  }

  clearTokens(): void {
    this.tokens.clear();
  }
}

// Convenience functions for common usage patterns

export async function getWithPayment(
  url: string,
  wallet: WalletAdapter,
  maxFeeMsat?: number,
  config: RequestConfig = {}
): Promise<AxiosResponse> {
  const client = new IndubitablyBoltIngress({
    baseUrl: url,
    wallet,
    maxFeeMsat,
  });
  return client.get('/', config);
}

export async function postWithPayment(
  url: string,
  wallet: WalletAdapter,
  maxFeeMsat?: number,
  config: RequestConfig = {}
): Promise<AxiosResponse> {
  const client = new IndubitablyBoltIngress({
    baseUrl: url,
    wallet,
    maxFeeMsat,
  });
  return client.post('/', config);
}
