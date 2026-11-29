import * as Drawer from "@radix-ui/react-dialog";
import { AnimatePresence, motion } from "framer-motion";
import {
  BarChart3,
  Bookmark,
  Clapperboard,
  Compass,
  Fingerprint,
  History,
  Home,
  Info,
  LogOut,
  Menu as MenuIcon,
  PanelLeftClose,
  PanelLeftOpen,
  Scale,
  Settings,
  Sparkles,
  Tv,
  User,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { Button } from "@/components/common/Button";
import { Logo } from "@/components/common";
import { Menu } from "@/components/common/Menu";
import { useAuth } from "@/hooks/useAuth";
import { compareStore, useCompare } from "@/store/compare";
import { cn } from "@/utils/format";
import { SearchBox } from "./SearchBox";

export const NAVIGATION = [
  { to: "/", label: "Home", icon: Home },
  { to: "/discover", label: "Discover", icon: Compass },
  { to: "/movies", label: "Movies", icon: Clapperboard },
  { to: "/tv-shows", label: "TV Shows", icon: Tv },
  { to: "/recommendations", label: "Recommendations", icon: Sparkles },
  { to: "/watchlist", label: "Watchlist", icon: Bookmark },
  { to: "/history", label: "History", icon: History },
  { to: "/taste", label: "Taste Profile", icon: Fingerprint },
  { to: "/analytics", label: "Analytics", icon: BarChart3 },
  { to: "/settings", label: "Settings", icon: Settings },
] as const;

const COLLAPSE_KEY = "cinemind.sidebar";

function Links({ collapsed, onNavigate }: { collapsed?: boolean; onNavigate?: () => void }) {
  return (
    <ul className="space-y-1">
      {[...NAVIGATION, { to: "/about", label: "About & credits", icon: Info }].map((item) => (
        <li key={item.to}>
          <NavLink
            to={item.to}
            end={item.to === "/"}
            onClick={onNavigate}
            title={collapsed ? item.label : undefined}
            className={({ isActive }) =>
              cn(
                "flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors",
                collapsed && "justify-center px-0",
                isActive ? "bg-accent/12 text-accent" : "text-muted hover:bg-surface-2 hover:text-ink",
              )
            }
          >
            <item.icon className="size-[1.15rem] shrink-0" aria-hidden />
            <span className={cn(collapsed && "sr-only")}>{item.label}</span>
          </NavLink>
        </li>
      ))}
    </ul>
  );
}

function CompareTray() {
  const entries = useCompare();
  const location = useLocation();
  const visible = entries.length > 0 && location.pathname !== "/compare";
  return (
    <AnimatePresence>
      {visible && (
        <motion.div
          initial={{ y: 80, opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          exit={{ y: 80, opacity: 0 }}
          className="fixed inset-x-3 bottom-20 z-30 mx-auto flex max-w-xl items-center gap-3 rounded-2xl border border-line-strong bg-surface-2 px-4 py-3 shadow-2xl md:bottom-5"
        >
          <Scale className="size-5 shrink-0 text-accent" aria-hidden />
          <p className="min-w-0 flex-1 truncate text-sm">{entries.map((e) => e.title).join(" vs ")}</p>
          <Button size="sm" variant="ghost" onClick={compareStore.clear}>
            Clear
          </Button>
          {entries.length >= 2 ? (
            <Button size="sm" variant="primary" asChild>
              <Link to="/compare">Compare ({entries.length})</Link>
            </Button>
          ) : (
            <span className="text-xs text-faint">Add one more</span>
          )}
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function AppShell() {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSE_KEY) === "1");
  const [drawer, setDrawer] = useState(false);
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => localStorage.setItem(COLLAPSE_KEY, collapsed ? "1" : "0"), [collapsed]);
  useEffect(() => {
    setDrawer(false);
    window.scrollTo(0, 0);
  }, [location.pathname]);

  return (
    <div className="min-h-screen">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[80] focus:rounded-lg focus:bg-accent focus:px-4 focus:py-2 focus:text-accent-ink"
      >
        Skip to content
      </a>

      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-30 hidden flex-col border-r border-line bg-surface md:flex",
          collapsed ? "w-[4.5rem]" : "w-60",
        )}
      >
        <div className={cn("flex h-16 items-center px-4", collapsed && "justify-center px-0")}>
          <Link to="/" aria-label="CineMind home">
            <Logo compact={collapsed} />
          </Link>
        </div>
        <nav aria-label="Main" className="scrollbar-none flex-1 overflow-y-auto px-3 py-2">
          <Links collapsed={collapsed} />
        </nav>
        <div className="border-t border-line p-3">
          <Button
            variant="ghost"
            size="sm"
            className="w-full"
            onClick={() => setCollapsed((v) => !v)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? <PanelLeftOpen className="size-4" /> : <PanelLeftClose className="size-4" />}
            {!collapsed && "Collapse"}
          </Button>
        </div>
      </aside>

      <div className={cn("transition-[padding]", collapsed ? "md:pl-[4.5rem]" : "md:pl-60")}>
        <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-line bg-bg/95 px-4 md:px-8">
          <Drawer.Root open={drawer} onOpenChange={setDrawer}>
            <Drawer.Trigger asChild>
              <Button variant="ghost" size="icon" className="md:hidden" aria-label="Open navigation">
                <MenuIcon className="size-5" />
              </Button>
            </Drawer.Trigger>
            <Drawer.Portal>
              <Drawer.Overlay className="fixed inset-0 z-50 bg-black/70" />
              <Drawer.Content
                aria-describedby={undefined}
                className="fixed inset-y-0 left-0 z-50 w-72 overflow-y-auto border-r border-line bg-surface p-4"
              >
                <div className="mb-4 flex items-center justify-between">
                  <Drawer.Title asChild>
                    <h2>
                      <Logo />
                    </h2>
                  </Drawer.Title>
                  <Drawer.Close aria-label="Close navigation" className="p-1 text-muted">
                    <X className="size-5" />
                  </Drawer.Close>
                </div>
                <nav aria-label="Mobile">
                  <Links onNavigate={() => setDrawer(false)} />
                </nav>
              </Drawer.Content>
            </Drawer.Portal>
          </Drawer.Root>
          <SearchBox />
          <div className="ml-auto">
            <Menu
              label={user?.is_guest ? "Guest account" : user?.email}
              trigger={
                <button
                  type="button"
                  aria-label="Account menu"
                  className="flex size-9 items-center justify-center overflow-hidden rounded-full bg-surface-3 text-sm font-semibold"
                >
                  {user?.avatar_url ? (
                    <img src={user.avatar_url} alt="" className="size-full object-cover" />
                  ) : (
                    user?.display_name.slice(0, 1).toUpperCase()
                  )}
                </button>
              }
              entries={[
                { label: "Your taste profile", icon: <User className="size-4" />, onSelect: () => navigate("/taste") },
                { label: "Settings", icon: <Settings className="size-4" />, onSelect: () => navigate("/settings") },
                { label: "sep", separator: true },
                { label: "Sign out", icon: <LogOut className="size-4" />, onSelect: () => {
                  const warning = "A guest account cannot be reopened after signing out. Sign out anyway?";
                  if (!user?.is_guest || window.confirm(warning)) void logout();
                } },
              ]}
            />
          </div>
        </header>

        {user?.is_guest && (
          <p className="border-b border-line bg-surface px-4 py-2 text-center text-xs text-muted">
            You are browsing as a guest.{" "}
            <Link to="/settings?tab=account" className="text-accent underline">
              Create an account to keep your history
            </Link>
          </p>
        )}
        <main id="main" className="mx-auto max-w-[96rem] px-4 pb-28 pt-6 md:px-8 md:pb-16">
          <motion.div key={location.pathname} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.22 }}>
            <Outlet />
          </motion.div>
          <footer className="mt-16 border-t border-line pt-5 text-xs text-faint">
            Metadata comes from third-party providers.{" "}
            <Link to="/about" className="underline hover:text-ink">
              Credits and attribution
            </Link>
          </footer>
        </main>
      </div>

      <nav
        aria-label="Quick"
        className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-line bg-surface md:hidden"
      >
        {[NAVIGATION[0], NAVIGATION[1], NAVIGATION[4], NAVIGATION[5]].map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.to === "/"}
            className={({ isActive }) =>
              cn("flex flex-col items-center gap-1 py-2 text-[11px]", isActive ? "text-accent" : "text-muted")
            }
          >
            <item.icon className="size-5" aria-hidden />
            {item.label === "Recommendations" ? "For you" : item.label}
          </NavLink>
        ))}
        <button type="button" onClick={() => setDrawer(true)} className="flex flex-col items-center gap-1 py-2 text-[11px] text-muted">
          <MenuIcon className="size-5" aria-hidden />
          More
        </button>
      </nav>
      <CompareTray />
    </div>
  );
}
