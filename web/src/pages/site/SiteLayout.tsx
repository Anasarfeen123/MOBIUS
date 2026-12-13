import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { Icon } from "../../components/Icon";
import { Wordmark } from "../../components/ui";
import { applyTheme, readTheme, type Theme } from "../../lib/theme";
import { CursorToggle, DraftingCursor } from "../../components/DraftingCursor";

const REPO = "https://github.com/Anasarfeen123/MOBIUS";

/** The three story pages, in reading order. Home links into them; each page hands on to the next. */
export const STORY = [
  { to: "/stages", label: "Stages", title: "Seven stages, one loop" },
  {
    to: "/provenance",
    label: "Provenance",
    title: "One number, traced end to end",
  },
  { to: "/study", label: "Study", title: "Nexon petrol vs Nexon.ev" },
] as const;

function ThemeButton() {
  const [theme, setTheme] = useState<Theme>(readTheme);
  const next: Theme = theme === "light" ? "dark" : "light";
  return (
    <button
      type="button"
      className="pill-icon"
      onClick={() => {
        applyTheme(next);
        setTheme(next);
      }}
      aria-label={`Switch to ${next} theme`}
      title={`Switch to ${next} theme`}
    >
      <Icon name={theme === "light" ? "moon" : "sun"} />
    </button>
  );
}

function PillNav() {
  const [open, setOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const { pathname } = useLocation();
  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 24);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  return (
    <header className="pill-nav-wrap" data-scrolled={scrolled} data-open={open}>
      <div className="pill-nav" data-open={open}>
        <div className="pill-brand">
          <Wordmark />
          <span className="pill-caption">
            Vehicle life cycle assessment · India
          </span>
        </div>
        <nav aria-label="Site" id="site-menu">
          {STORY.map((s) => (
            <NavLink key={s.to} to={s.to}>
              {s.label}
            </NavLink>
          ))}
          <NavLink to="/app/database">Database</NavLink>
        </nav>
        <div className="pill-actions">
          <CursorToggle />
          <ThemeButton />
          <button
            type="button"
            className="pill-icon pill-menu"
            aria-expanded={open}
            aria-controls="site-menu"
            aria-label={open ? "Close menu" : "Open menu"}
            onClick={() => setOpen((o) => !o)}
          >
            <Icon name={open ? "x" : "menu"} />
          </button>
          <Link className="btn btn-primary btn-sm pill-cta" to="/app">
            <span className="pill-cta-long">Open the simulation</span>
            <span className="pill-cta-short">Simulate</span>
            <Icon name="arrowRight" />
          </Link>
        </div>
      </div>
    </header>
  );
}

function SiteFooter() {
  return (
    <footer className="site-footer">
      <div className="site-footer-card">
        <div className="site-footer-cols">
          <div className="site-footer-about">
            <Wordmark />
            <p>
              India-specific vehicle life cycle assessment where every number
              opens at its source.
            </p>
          </div>
          <nav aria-label="Story">
            <strong>Story</strong>
            {STORY.map((s) => (
              <Link key={s.to} to={s.to}>
                {s.label}
              </Link>
            ))}
          </nav>
          <nav aria-label="Product">
            <strong>Product</strong>
            <Link to="/app">Simulation</Link>
            <Link to="/app/database">Database</Link>
            <Link to="/app/methodology">Methodology</Link>
            <Link to="/app/reports">Reports</Link>
          </nav>
          <nav aria-label="Project">
            <strong>Project</strong>
            <a href={REPO} target="_blank" rel="noreferrer">
              GitHub
            </a>
            <span>Techfest 2026-27, Challenge 2</span>
            <span>ISO 14040/14044 structure; no conformity claimed</span>
          </nav>
        </div>
        <div className="site-footer-mark" aria-hidden="true">
          MOBIUS
        </div>
      </div>
    </footer>
  );
}

export function SiteLayout() {
  const { pathname, hash } = useLocation();
  useEffect(() => {
    const target = hash ? document.getElementById(hash.slice(1)) : null;
    if (target)
      requestAnimationFrame(() => target.scrollIntoView({ block: "start" }));
    else window.scrollTo(0, 0);
  }, [pathname, hash]);
  return (
    <div className="site">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <PillNav />
      <main id="main" tabIndex={-1}>
        <div key={pathname} className="site-route-in">
          <Outlet />
        </div>
      </main>
      <SiteFooter />
      <DraftingCursor variant="site" />
    </div>
  );
}

/** A story page opens with one centred headline and one sentence, nothing else. */
export function PageHero({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <section className="page-hero">
      <h1>
        {title.split(" ").map((word, i, all) => (
          <span key={i}>
            <span className="word-rise" style={{ ["--w" as string]: i }}>
              {word}
            </span>
            {i < all.length - 1 && " "}
          </span>
        ))}
      </h1>
      <p>{children}</p>
    </section>
  );
}

/** The hand-off at the foot of each story page. */
export function NextPage({
  current,
}: {
  current: (typeof STORY)[number]["to"];
}) {
  const i = STORY.findIndex((s) => s.to === current);
  const next = STORY[i + 1];
  return (
    <section className="next-page">
      {next ? (
        <Link to={next.to} className="next-page-link">
          <span className="next-page-label">Next</span>
          <span className="next-page-title">{next.title}</span>
          <Icon name="arrowRight" />
        </Link>
      ) : (
        <Link to="/app" className="next-page-link">
          <span className="next-page-label">Now try it</span>
          <span className="next-page-title">Open the simulation</span>
          <Icon name="arrowRight" />
        </Link>
      )}
    </section>
  );
}
