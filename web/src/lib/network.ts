/**
 * Which Mezo network the UI targets.
 *
 * Chain id 31611 and the Matsnet explorer host were hardcoded across four components,
 * so pointing the app at mainnet meant editing them all. `VITE_MEZO_NETWORK` selects
 * the network instead; testnet stays the default so existing builds are unaffected.
 *
 * Mainnet values are not guessed: prompting a wallet to sign for the wrong chain id
 * either fails or produces a signature valid on a chain the user did not intend. They
 * must be supplied via VITE_MEZO_MAINNET_CHAIN_ID / VITE_MEZO_MAINNET_EXPLORER_URL.
 */

export type MezoNetworkName = "testnet" | "mainnet";

export interface MezoNetwork {
  name: MezoNetworkName;
  chainId: number;
  explorerBase: string;
  isMainnet: boolean;
}

export class NetworkConfigError extends Error {}

const TESTNET: MezoNetwork = {
  name: "testnet",
  chainId: 31611,
  explorerBase: "https://explorer.test.mezo.org",
  isMainnet: false,
};

function readMainnet(): MezoNetwork {
  const rawChainId = import.meta.env.VITE_MEZO_MAINNET_CHAIN_ID?.trim();
  const explorer = import.meta.env.VITE_MEZO_MAINNET_EXPLORER_URL?.trim();

  const missing: string[] = [];
  if (!rawChainId) missing.push("VITE_MEZO_MAINNET_CHAIN_ID");
  if (!explorer) missing.push("VITE_MEZO_MAINNET_EXPLORER_URL");
  if (missing.length > 0) {
    throw new NetworkConfigError(
      `VITE_MEZO_NETWORK=mainnet requires ${missing.join(", ")}. These are not ` +
        "defaulted on purpose: a wrong chain id makes the wallet sign for the wrong chain.",
    );
  }

  const chainId = Number(rawChainId);
  if (!Number.isInteger(chainId) || chainId <= 0) {
    throw new NetworkConfigError(
      `VITE_MEZO_MAINNET_CHAIN_ID must be a positive integer, got ${rawChainId}`,
    );
  }

  return {
    name: "mainnet",
    chainId,
    explorerBase: explorer!.replace(/\/+$/, ""),
    isMainnet: true,
  };
}

export function getNetwork(): MezoNetwork {
  const selected = (import.meta.env.VITE_MEZO_NETWORK ?? "testnet")
    .trim()
    .toLowerCase();
  if (selected === "mainnet") return readMainnet();
  if (selected === "testnet" || selected === "") return TESTNET;
  throw new NetworkConfigError(
    `VITE_MEZO_NETWORK must be "testnet" or "mainnet", got "${selected}"`,
  );
}

export const MEZO_NETWORK = getNetwork();
export const MEZO_CHAIN_ID = MEZO_NETWORK.chainId;
export const EXPLORER_BASE = MEZO_NETWORK.explorerBase;

export function explorerTxUrl(txHash: string): string {
  const prefixed = txHash.startsWith("0x") ? txHash : `0x${txHash}`;
  return `${EXPLORER_BASE}/tx/${prefixed}`;
}

export function explorerAddressUrl(address: string): string {
  return `${EXPLORER_BASE}/address/${address}`;
}
