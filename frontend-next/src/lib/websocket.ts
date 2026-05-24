"use client";

import type { WsAlertEvent } from "@/types";
import { getWebSocketUrl } from "./api";

export type WsEventHandler = (event: WsAlertEvent) => void;

export class AlertWebSocket {
  private ws: WebSocket | null = null;
  private handlers: Set<WsEventHandler> = new Set();
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private maxRetries = 5;
  private retryCount = 0;
  private retryDelay = 2000;
  private closed = false;

  connect() {
    // Avoid duplicate connections: skip if already open or currently connecting
    if (this.closed) return;
    if (
      this.ws &&
      (this.ws.readyState === WebSocket.OPEN ||
        this.ws.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }

    try {
      const url = getWebSocketUrl();
      this.ws = new WebSocket(url);

      this.ws.onopen = () => {
        this.retryCount = 0;
      };

      this.ws.onmessage = (msg: MessageEvent) => {
        try {
          const data = JSON.parse(msg.data) as WsAlertEvent;
          this.handlers.forEach((fn) => fn(data));
        } catch {
          // Ignore malformed messages
        }
      };

      this.ws.onclose = () => {
        if (!this.closed && this.retryCount < this.maxRetries) {
          this.reconnectTimer = setTimeout(() => {
            this.retryCount++;
            this.connect();
          }, this.retryDelay * Math.pow(2, this.retryCount));
        }
      };

      this.ws.onerror = () => {
        this.ws?.close();
      };
    } catch {
      // Connection failed, will retry via onclose
    }
  }

  disconnect() {
    this.closed = true;
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    this.ws?.close();
    this.ws = null;
  }

  subscribe(handler: WsEventHandler): () => void {
    this.handlers.add(handler);
    return () => {
      this.handlers.delete(handler);
    };
  }

  get isConnected(): boolean {
    return this.ws?.readyState === WebSocket.OPEN;
  }
}

// Singleton
export const alertWs = new AlertWebSocket();
