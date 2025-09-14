/**
 * L402 API Client - JavaScript SDK for Lightning HTTP 402 APIs
 */

export { IndubitablyBoltIngress, getWithPayment, postWithPayment } from './client';
export {
  MockWallet,
  WebLNWallet,
  LNbitsWallet,
  NWCWallet,
  LNDWallet,
} from './wallets';
export {
  WalletAdapter,
  PaymentResult,
  L402Challenge,
  L402Token,
  WalletInfo,
  IndubitablyBoltIngressConfig,
  RequestConfig,
  L402Error,
  PaymentError,
  WalletError,
  AuthenticationError,
  // Deprecated alias re-exported for compatibility
  L402ClientConfig,
} from './types';
export { IndubitablyBoltIngressConfig as IBoltIngressConfig } from './types';

// Version
export const version = '0.1.0';
