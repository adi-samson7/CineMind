import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "framer-motion";
import { Component, useState, type ReactNode } from "react";
import { ToastProvider } from "@/components/common/Toast";
import { AuthProvider } from "@/hooks/useAuth";
import { ApiError } from "@/services/api";

class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div role="alert" className="mx-auto max-w-md p-10 text-center">
        <h1 className="text-2xl font-semibold">Something broke on this screen</h1>
        <p className="mt-2 text-sm text-muted">Your data is safe. Reload to continue.</p>
        <button type="button" className="mt-5 rounded-lg bg-accent px-4 py-2 text-sm font-medium text-accent-ink" onClick={() => window.location.assign("/")}>
          Reload CineMind
        </button>
      </div>
    );
  }
}

export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        refetchOnWindowFocus: false,
        // Client errors will not succeed on retry.
        retry: (failures, error) => !(error instanceof ApiError && error.status >= 400 && error.status < 500) && failures < 1,
      },
    },
  });
}

export function Providers({ children, client }: { children: ReactNode; client?: QueryClient }) {
  const [fallback] = useState(createQueryClient);
  return (
    <ErrorBoundary>
      <QueryClientProvider client={client ?? fallback}>
        <MotionConfig reducedMotion="user">
          <ToastProvider>
            <AuthProvider>{children}</AuthProvider>
          </ToastProvider>
        </MotionConfig>
      </QueryClientProvider>
    </ErrorBoundary>
  );
}
