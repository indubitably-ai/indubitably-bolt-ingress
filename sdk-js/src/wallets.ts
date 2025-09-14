/**
 * Wallet Adapters for L402 Client
 */

import axios, { AxiosInstance } from 'axios';
import {
  WalletAdapter,
  PaymentResult,
  WalletInfo,
  PaymentError,
  WalletError,
} from './types';

/**
 * Mock wallet for testing and development
 */
export class MockWallet extends WalletAdapter {
  private autoPay: boolean;
  private failRate: number;
  private payments: Map<string, PaymentResult> = new Map();

  constructor(autoPay: boolean = true, failRate: number = 0.0) {
    super();
    this.autoPay = autoPay;
    this.failRate = failRate;
  }

  async payInvoice(
    invoice: string,
    maxFeeMsat?: number,
    timeoutMs?: number
  ): Promise<PaymentResult> {
    if (!this.autoPay) {
      throw new PaymentError('Mock wallet configured not to pay');
    }

    // Simulate random failures
    if (Math.random() < this.failRate) {
      throw new PaymentError('Mock payment failed (simulated)');
    }

    // Simulate payment delay
    await new Promise(resolve => setTimeout(resolve, 100));

    // Generate mock payment result
    const paymentHash = `mock_hash_${this.payments.size.toString().padStart(4, '0')}`;
    const preimage = `mock_preimage_${this.payments.size.toString().padStart(4, '0')}`;
    const amountMsat = 3000; // Mock amount

    const result: PaymentResult = {
      preimage,
      paymentHash,
      amountMsat,
      feeMsat: 0,
    };

    this.payments.set(paymentHash, result);
    return result;
  }

  async getInfo(): Promise<WalletInfo> {
    return {
      type: 'mock',
      autoPay: this.autoPay,
      failRate: this.failRate,
      paymentsCount: this.payments.size,
    };
  }
}

/**
 * WebLN wallet adapter (for browser extension wallets like Alby)
 */
export class WebLNWallet extends WalletAdapter {
  private webln: any;

  constructor() {
    super();
    if (typeof window === 'undefined') {
      throw new WalletError('WebLN is only available in browser environments');
    }
    this.webln = (window as any).webln;
  }

  async payInvoice(
    invoice: string,
    maxFeeMsat?: number,
    timeoutMs?: number
  ): Promise<PaymentResult> {
    if (!this.webln) {
      throw new WalletError('WebLN not available');
    }

    try {
      // Enable WebLN if not already enabled
      if (!this.webln.enabled) {
        await this.webln.enable();
      }

      // Send payment
      const response = await this.webln.sendPayment(invoice);

      return {
        preimage: response.preimage,
        paymentHash: response.paymentHash || '',
        amountMsat: 0, // WebLN doesn't always provide amount
        feeMsat: 0,
      };
    } catch (error) {
      throw new PaymentError(`WebLN payment failed: ${error}`);
    }
  }

  async getInfo(): Promise<WalletInfo> {
    if (!this.webln) {
      throw new WalletError('WebLN not available');
    }

    try {
      const info = await this.webln.getInfo();
      return {
        type: 'webln',
        node: info.node || {},
        enabled: this.webln.enabled,
      };
    } catch (error) {
      throw new WalletError(`Failed to get WebLN info: ${error}`);
    }
  }
}

/**
 * LNbits wallet adapter
 */
export class LNbitsWallet extends WalletAdapter {
  private baseUrl: string;
  private apiKey: string;
  private client: AxiosInstance;

  constructor(baseUrl: string, apiKey: string) {
    super();
    this.baseUrl = baseUrl.replace(/\/$/, '');
    this.apiKey = apiKey;
    this.client = axios.create({
      baseURL: this.baseUrl,
      headers: {
        'X-Api-Key': apiKey,
      },
      timeout: 30000,
    });
  }

  async payInvoice(
    invoice: string,
    maxFeeMsat?: number,
    timeoutMs?: number
  ): Promise<PaymentResult> {
    try {
      // Create payment
      const paymentResponse = await this.client.post('/api/v1/payments', {
        out: true,
        bolt11: invoice,
      });

      const paymentHash = paymentResponse.data.payment_hash;

      // Poll for payment completion
      const maxAttempts = Math.floor((timeoutMs || 30000) / 1000);
      for (let i = 0; i < maxAttempts; i++) {
        const checkResponse = await this.client.get(
          `/api/v1/payments/${paymentHash}`
        );

        const paymentStatus = checkResponse.data;

        if (paymentStatus.paid) {
          return {
            preimage: paymentStatus.preimage,
            paymentHash,
            amountMsat: paymentStatus.amount * 1000,
            feeMsat: (paymentStatus.fee || 0) * 1000,
          };
        }

        await new Promise(resolve => setTimeout(resolve, 1000));
      }

      throw new PaymentError('Payment timeout');
    } catch (error) {
      if (axios.isAxiosError(error)) {
        throw new PaymentError(`LNbits payment failed: ${error.message}`);
      }
      throw new WalletError(`Unexpected error: ${error}`);
    }
  }

  async getInfo(): Promise<WalletInfo> {
    try {
      const response = await this.client.get('/api/v1/wallet');
      const walletInfo = response.data;

      return {
        type: 'lnbits',
        baseUrl: this.baseUrl,
        name: walletInfo.name || 'Unknown',
        balanceMsat: (walletInfo.balance || 0) * 1000,
      };
    } catch (error) {
      throw new WalletError(`Failed to get wallet info: ${error}`);
    }
  }
}

/**
 * Nostr Wallet Connect (NWC) adapter
 */
export class NWCWallet extends WalletAdapter {
  private connectionString: string;
  private relayUrl: string;
  private walletPubkey: string;
  private secret: string;

  constructor(connectionString: string) {
    super();
    this.connectionString = connectionString;
    
    // Parse NWC connection string
    // Format: nostr+walletconnect://pubkey?relay=wss://relay.url&secret=hex
    const url = new URL(connectionString);
    this.walletPubkey = url.hostname;
    this.relayUrl = url.searchParams.get('relay') || '';
    this.secret = url.searchParams.get('secret') || '';

    if (!this.walletPubkey || !this.relayUrl || !this.secret) {
      throw new WalletError('Invalid NWC connection string');
    }
  }

  async payInvoice(
    invoice: string,
    maxFeeMsat?: number,
    timeoutMs?: number
  ): Promise<PaymentResult> {
    // NWC implementation would require WebSocket connection to Nostr relay
    // This is a placeholder implementation
    throw new WalletError('NWC wallet not fully implemented yet');
  }

  async getInfo(): Promise<WalletInfo> {
    return {
      type: 'nwc',
      walletPubkey: this.walletPubkey,
      relayUrl: this.relayUrl,
      status: 'not_implemented',
    };
  }
}

/**
 * LND REST API wallet adapter
 */
export class LNDWallet extends WalletAdapter {
  private baseUrl: string;
  private macaroon: string;
  private client: AxiosInstance;

  constructor(baseUrl: string, macaroon: string, tlsCert?: string) {
    super();
    this.baseUrl = baseUrl.replace(/\/$/, '');
    this.macaroon = macaroon;

    this.client = axios.create({
      baseURL: this.baseUrl,
      headers: {
        'Grpc-Metadata-macaroon': macaroon,
      },
      timeout: 30000,
      // Note: In production, you'd need to handle TLS certificate validation
    });
  }

  async payInvoice(
    invoice: string,
    maxFeeMsat?: number,
    timeoutMs?: number
  ): Promise<PaymentResult> {
    try {
      // Send payment via LND REST API
      const response = await this.client.post('/v1/channels/transactions', {
        payment_request: invoice,
        fee_limit: {
          fixed_msat: maxFeeMsat?.toString(),
        },
      });

      const payment = response.data;

      if (payment.payment_error) {
        throw new PaymentError(`LND payment failed: ${payment.payment_error}`);
      }

      return {
        preimage: payment.payment_preimage,
        paymentHash: payment.payment_hash,
        amountMsat: parseInt(payment.value_msat || '0'),
        feeMsat: parseInt(payment.fee_msat || '0'),
      };
    } catch (error) {
      if (axios.isAxiosError(error)) {
        throw new PaymentError(`LND payment failed: ${error.message}`);
      }
      throw new WalletError(`Unexpected error: ${error}`);
    }
  }

  async getInfo(): Promise<WalletInfo> {
    try {
      const response = await this.client.get('/v1/getinfo');
      const info = response.data;

      return {
        type: 'lnd',
        baseUrl: this.baseUrl,
        alias: info.alias,
        pubkey: info.identity_pubkey,
        version: info.version,
        syncedToChain: info.synced_to_chain,
      };
    } catch (error) {
      throw new WalletError(`Failed to get LND info: ${error}`);
    }
  }
}
