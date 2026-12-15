import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import App from "./App";
import { CACHE_STALE_MS } from "./constants";

export function Providers() {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            retry: false,
            staleTime: CACHE_STALE_MS,
            refetchOnWindowFocus: false,
          },
        },
      }),
  );
  return (
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  );
}
