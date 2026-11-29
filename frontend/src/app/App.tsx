import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router";
import { ErrorState, GridSkeleton } from "@/components/common";
import { AppShell } from "@/components/layout/AppShell";
import { useAuth } from "@/hooks/useAuth";
import { ForgotPassword, Login, Register, ResetPassword } from "@/pages/Auth";
import { Movies, TVShows } from "@/pages/Browse";
import Home from "@/pages/Home";
import { About, NotFound, Person } from "@/pages/Misc";

// Heavier pages (and their chart library) load on demand.
const Analytics = lazy(() => import("@/pages/Analytics"));
const Compare = lazy(() => import("@/pages/Compare"));
const Discover = lazy(() => import("@/pages/Discover"));
const History = lazy(() => import("@/pages/History"));
const Onboarding = lazy(() => import("@/pages/Onboarding"));
const Recommendations = lazy(() => import("@/pages/Recommendations"));
const Settings = lazy(() => import("@/pages/Settings"));
const TasteProfile = lazy(() => import("@/pages/TasteProfile"));
const TitleDetail = lazy(() => import("@/pages/TitleDetail"));
const Watchlist = lazy(() => import("@/pages/Watchlist"));

function Protected({ children }: { children: React.ReactNode }) {
  const { user, loading, error } = useAuth();
  const location = useLocation();
  if (loading) {
    return (
      <div className="p-8" role="status" aria-label="Loading CineMind">
        <GridSkeleton count={6} />
      </div>
    );
  }
  if (error) {
    return (
      <div className="mx-auto max-w-lg p-8">
        <ErrorState error={error} retry={() => window.location.reload()} />
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <>{children}</>;
}

export default function App() {
  return (
    <Suspense fallback={<div className="p-8"><GridSkeleton count={6} /></div>}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/reset-password" element={<ResetPassword />} />
        <Route path="/onboarding" element={<Protected><Onboarding /></Protected>} />
        <Route element={<Protected><AppShell /></Protected>}>
          <Route index element={<Home />} />
          <Route path="discover" element={<Discover />} />
          <Route path="movies" element={<Movies />} />
          <Route path="tv-shows" element={<TVShows />} />
          <Route path="recommendations" element={<Recommendations />} />
          <Route path="watchlist" element={<Watchlist />} />
          <Route path="history" element={<History />} />
          <Route path="taste" element={<TasteProfile />} />
          <Route path="analytics" element={<Analytics />} />
          <Route path="settings" element={<Settings />} />
          <Route path="compare" element={<Compare />} />
          <Route path="about" element={<About />} />
          <Route path="movie/:id" element={<TitleDetail key="movie" media="movie" />} />
          <Route path="tv/:id" element={<TitleDetail key="tv" media="tv" />} />
          <Route path="person/:id" element={<Person />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </Suspense>
  );
}
