import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "./App.jsx";
import { ThemeProvider } from "./contexts/ThemeContext.jsx";
import { AuthProvider } from "./contexts/AuthContext.jsx";
import { BetSlipProvider } from "./contexts/BetSlipContext.jsx";
import "./styles/globals.css";

// Pages load on demand (App.jsx), so a tab left open across a deploy can ask for a page file
// the new build no longer has. Reload once to pick up the new build, rather than show an error.
// The timestamp stops a loop if the file is missing for some other reason.
window.addEventListener("vite:preloadError", (event) => {
  try {
    const last = Number(window.sessionStorage.getItem("fieldday.reloadedForBuild") || 0);
    if (Date.now() - last < 60_000) return;
    window.sessionStorage.setItem("fieldday.reloadedForBuild", String(Date.now()));
  } catch {
    return;
  }
  event.preventDefault();
  window.location.reload();
});

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
      staleTime: 30 * 1000,
    },
  },
});

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <ThemeProvider>
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          {/* Inside AuthProvider: the slip is submitted as the signed-in user,
              and outside the Router on purpose - it has to outlive the route
              changes that were previously wiping it. */}
          <BetSlipProvider>
            <App />
          </BetSlipProvider>
        </AuthProvider>
      </QueryClientProvider>
    </ThemeProvider>
  </React.StrictMode>
);
