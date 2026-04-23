/// <reference types="vite/client" />

declare global {
  interface Window {
    ipc: {
      invoke<T = unknown>(channel: string, ...args: unknown[]): Promise<T>;
      on(channel: string, listener: (...args: unknown[]) => void): () => void;
    };
  }
}

export {};
