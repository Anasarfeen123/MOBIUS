import { createContext, useContext, useEffect, useState, type CSSProperties, type MouseEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Page } from "../components/AppShell";
import { Icon, type IconName } from "../components/Icon";
import { Panel } from "../components/ui";

/** Sections, in page order; the side list tracks whichever one is being read. */
const SECTIONS = [
  { id: "frame", label: "Study frame" },
  { id: "phases", label: "Four phases" },
  { id: "boundary", label: "System boundary" },
  { id: "calculations", label: "Core calculations" },
  { id: "symbols", label: "Key symbols" },
  { id: "reading", label: "How results are read" },
] as const;

const PHASES: [IconName, string, string][] = [
  ["compare", "Goal & scope", "Set the comparison, functional unit and system boundary."],
  ["layers", "Inventory", "Gather India-specific records; keep proxies and estimates labelled."],
  ["leaf", "Impact assessment", "Apply one pinned IPCC AR6 GWP100 characterisation set."],
  ["chart", "Interpretation", "Read stage contributions, sensitivity, breakeven and data quality."],
];

/**
 * The seven stages and how the breakeven split treats them (docs/methodology.md §2.3): fixed emissions F
 * are carried before the first kilometre (materials, components incl. battery, assembly, distribution,
 * end-of-life burdens); distance-dependent emissions v grow with every kilometre (use, maintenance).
 */
const STAGES: { key: string; icon: IconName; title: string; kind: "fixed" | "km" }[] = [
  { key: "materials", icon: "materials", title: "Materials", kind: "fixed" },
  { key: "components", icon: "components", title: "Components", kind: "fixed" },
  { key: "assembly", icon: "assembly", title: "Assembly", kind: "fixed" },
  { key: "distribution", icon: "distribution", title: "Distribution", kind: "fixed" },
  { key: "use", icon: "use", title: "Use", kind: "km" },
  { key: "maintenance", icon: "maintenance", title: "Maintenance", kind: "km" },
  { key: "end_of_life", icon: "end_of_life", title: "End of life", kind: "fixed" },
];

const FRAME: [IconName, string, string][] = [
  ["compare", "Goal", "Compare vehicles serving the same function under India-specific assumptions."],
  ["CAR", "Functional unit", "Vehicle-km for cars and two-wheelers; passenger-km for buses; tonne-km for goods. Three-wheelers follow their use."],
  ["layers", "Boundary", "Cradle to grave across seven lifecycle stages."],
  ["leaf", "Impact", "Climate change · GWP100 · one pinned IPCC AR6 set per run."],
  ["flag", "Geography", "Production and use in India. Foreign inputs stay labelled PROXY or ADAPTED."],
  ["x", "Cut-off", "Capital goods and infrastructure are excluded from this screening study."],
];

const DOC = "https://github.com/Anasarfeen123/MOBIUS/blob/main/docs/methodology.md";

// ------------------------------------------------------------------ math typesetting
/** Which symbol is under the pointer; the equations and the symbol table light it together. */
const SymbolLens = createContext<{ lit: string | null; light: (id: string | null) => void }>({ lit: null, light: () => {} });

/** A symbol in an equation or the table. Hovering it lights every other use of the same symbol. */
function S({ id, children }: { id: string; children: ReactNode }) {
  const { lit, light } = useContext(SymbolLens);
  return (
    <var className="m-sym" data-lit={lit === id || undefined} onMouseEnter={() => light(id)} onMouseLeave={() => light(null)}>
      {children}
    </var>
  );
}

function Frac({ n, d }: { n: ReactNode; d: ReactNode }) {
  return (
    <span className="m-frac">
      <span className="m-num">{n}</span>
      <span className="m-den">{d}</span>
    </span>
  );
}

/** A stage term of the lifecycle total, underlined in that stage's chart colour. */
function StageTerm({ stage, sub }: { stage: string; sub: string }) {
  return (
    <span className="m-stage" style={{ "--c": `var(--stage-${stage})` } as CSSProperties}>
      GWP<sub>{sub}</sub>
    </span>
  );
}

/** One equation: typeset for reading, the plain-text form kept as its accessible name and tooltip. */
function Equation({ text, children }: { text: string; children: ReactNode }) {
  return (
    <div className="m-eq" role="math" aria-label={text} title={text}>
      {children}
    </div>
  );
}

const SYMBOLS: { id: string; sym: ReactNode; meaning: string; unit: string; code?: string }[] = [
  { id: "L", sym: <>L, L<sub>y</sub></>, meaning: "Lifetime distance; distance travelled in year y (the years sum to L).", unit: "km", code: "lifetime_km" },
  { id: "eta_batt", sym: <>η<sub>batt</sub></>, meaning: "Battery-side EV efficiency; never treated as wall-side.", unit: "km/kWh", code: "eta_batt" },
  { id: "eta_chg", sym: <>η<sub>chg</sub></>, meaning: "Charging efficiency from wall energy to battery energy.", unit: "fraction", code: "eta_chg" },
  { id: "k_rw", sym: <>k<sub>rw</sub></>, meaning: "Real-world-to-test adjustment; set to 1 for measured real-world inputs.", unit: "ratio", code: "k_rw" },
  { id: "lambda_td", sym: <>λ<sub>T&amp;D</sub></>, meaning: "Electricity transmission and distribution loss share (not AT&C loss).", unit: "fraction", code: "lambda_td" },
  { id: "ef_grid", sym: <>EF<sub>grid</sub>(y)</>, meaning: "Grid emission factor for year y.", unit: "kg CO₂/kWh", code: "grid_ef" },
  { id: "fe_test", sym: <>FE<sub>test</sub></>, meaning: "Test-cycle fuel economy (manufacturer claim).", unit: "km/L", code: "fe_test" },
  { id: "ef_tailpipe", sym: <>EF<sub>tailpipe</sub></>, meaning: "Fossil tailpipe CO₂ per litre of blended fuel, derived from the fuel's carbon factor, calorific value, density and petrol share.", unit: "kg CO₂/L" },
  { id: "ef_wtt", sym: <>EF<sub>WTT</sub></>, meaning: "Well-to-tank factor; zero in the base case, used only in the full-chain scenario.", unit: "kg CO₂e/L" },
  { id: "F", sym: "F", meaning: "Fixed lifecycle emissions for each vehicle: materials, components incl. battery, assembly, distribution, end-of-life burdens.", unit: "kg CO₂e" },
  { id: "v", sym: "v", meaning: "Distance-based emissions per kilometre for each vehicle: use and maintenance.", unit: "kg CO₂e/km" },
  { id: "dstar", sym: "d*", meaning: "Breakeven distance, where the two cumulative totals meet.", unit: "km" },
];

/** The five breakeven outcomes (docs/methodology.md §2.3). */
const OUTCOMES: [ReactNode, ReactNode, string][] = [
  [<>v<sub>ICE</sub> &gt; v<sub>EV</sub></>, <>F<sub>EV</sub> &gt; F<sub>ICE</sub></>, "EV lower beyond d*"],
  [<>v<sub>ICE</sub> &gt; v<sub>EV</sub></>, <>F<sub>EV</sub> ≤ F<sub>ICE</sub></>, "EV lower from the first km"],
  [<>v<sub>ICE</sub> &lt; v<sub>EV</sub></>, <>F<sub>EV</sub> &lt; F<sub>ICE</sub></>, "EV lower only up to d*"],
  [<>v<sub>ICE</sub> &lt; v<sub>EV</sub></>, <>F<sub>EV</sub> ≥ F<sub>ICE</sub></>, "EV never lower"],
  [<>v<sub>ICE</sub> = v<sub>EV</sub></>, "any", "No crossover; lower F stays lower"],
];

const READING: { icon: IconName; title: string; text: string; tab: string }[] = [
  { icon: "materials", title: "Stage contributions", text: "See where lifecycle emissions occur, with end-of-life credits separate.", tab: "lifecycle" },
  { icon: "chart", title: "One-at-a-time sensitivity", text: "See which changed input moves the comparison most.", tab: "sensitivity" },
  { icon: "compare", title: "Breakeven distance", text: "Reported with the lifetime context; no crossover is labelled clearly when none occurs.", tab: "breakeven" },
  { icon: "shield", title: "Data quality", text: "PROXY, ADAPTED and ESTIMATED shares remain visible in the result.", tab: "inputs" },
];

// ------------------------------------------------------------------ on-this-page list
function useActiveSection(ids: readonly string[]) {
  const [active, setActive] = useState<string>(ids[0]);
  useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    const els = ids.map((id) => document.getElementById(id)).filter((el): el is HTMLElement => !!el);
    // A section counts as read while it crosses a band a little above the middle of the screen.
    const io = new IntersectionObserver(
      (entries) => {
        const hit = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
        if (hit) setActive(hit.target.id);
      },
      { rootMargin: "-30% 0px -60% 0px" },
    );
    els.forEach((el) => io.observe(el));
    // The last sections are short and may never reach the band: at the very bottom, the last one is read.
    const onScroll = () => {
      if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4) setActive(ids[ids.length - 1]);
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      io.disconnect();
      window.removeEventListener("scroll", onScroll);
    };
  }, [ids]);
  return active;
}

function OnThisPage() {
  const active = useActiveSection(SECTIONS.map((s) => s.id));
  const jump = (id: string) => (e: MouseEvent) => {
    const el = document.getElementById(id);
    if (!el) return;
    e.preventDefault();
    const reduce = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    el.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
    window.history.replaceState(null, "", `#${id}`);
  };
  return (
    <nav className="method-toc" aria-label="On this page">
      <span className="method-toc-label">On this page</span>
      <ol>
        {SECTIONS.map((s, i) => (
          <li key={s.id}>
            <a href={`#${s.id}`} onClick={jump(s.id)} aria-current={active === s.id ? "location" : undefined}>
              <span className="method-toc-n">{String(i + 1).padStart(2, "0")}</span>
              {s.label}
            </a>
          </li>
        ))}
      </ol>
      <a className="method-toc-doc" href={DOC} target="_blank" rel="noreferrer">
        Full document <Icon name="external" />
      </a>
    </nav>
  );
}

// ------------------------------------------------------------------ page
export function Methodology() {
  const [lit, light] = useState<string | null>(null);
  return (
    <Page
      title="LCA methodology"
      crumbs={[{ to: "/", label: "MOBIUS" }, { label: "Methodology" }]}
      actions={
        <a className="btn btn-glass btn-sm" href={DOC} target="_blank" rel="noreferrer">
          Full document <Icon name="external" />
        </a>
      }
    >
      <div className="method-layout">
        <div className="method-main">
          <section id="frame" className="method-anchor" aria-label="Study frame">
            <Panel
              title="Study frame"
              sub="A climate-only screening comparison of vehicles with the same function, using transparent India-specific assumptions."
              className="method-panel"
            >
              <dl className="method-frame">
                {FRAME.map(([icon, label, value]) => (
                  <div className="method-frame-item" key={label}>
                    <dt>
                      <span className="method-frame-icon" aria-hidden="true">
                        <Icon name={icon} />
                      </span>
                      {label}
                    </dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
              <p className="method-caveat">
                <Icon name="info" /> Structure follows ISO 14040/14044; MOBIUS does not claim ISO conformity or third-party critical review.
              </p>
            </Panel>
          </section>

          <section id="phases" className="method-anchor" aria-label="Four phases of the assessment">
            <Panel
              title="Four phases of the assessment"
              sub="The workflow follows the familiar ISO life cycle assessment structure, with each phase carried into the audit trail."
              className="method-panel"
            >
              <ol className="method-phases">
                {PHASES.map(([icon, title, description], index) => (
                  <li className="method-phase" key={title}>
                    <span className="method-phase-index">{String(index + 1).padStart(2, "0")}</span>
                    <span className="method-phase-icon">
                      <Icon name={icon} />
                    </span>
                    <h3>{title}</h3>
                    <p>{description}</p>
                  </li>
                ))}
              </ol>
            </Panel>
          </section>

          <section id="boundary" className="method-anchor" aria-label="System boundary">
            <Panel
              title="Cradle-to-grave system boundary"
              sub="Every comparison uses the same seven stages. Stage-level results keep the data quality visible."
              className="method-panel"
            >
              <div className="method-boundary-scroll" role="region" aria-label="Lifecycle stages" tabIndex={0}>
                <div className="method-boundary-grid">
                  <div className="method-groups" aria-hidden="true">
                    <span className="method-group" data-kind="fixed" style={{ gridColumn: "1 / span 4" }}>
                      Fixed <b>F</b> · before the first km
                    </span>
                    <span className="method-group" data-kind="km" style={{ gridColumn: "5 / span 2" }}>
                      Per km <b>v</b> · grows with distance
                    </span>
                    <span className="method-group" data-kind="fixed" style={{ gridColumn: "7 / span 1" }}>
                      Fixed <b>F</b>
                    </span>
                  </div>
                  <ol className="method-boundary" aria-label="Lifecycle stages, from materials to end of life">
                    {STAGES.map((st, index) => (
                      <li className="method-stage" key={st.key} data-kind={st.kind} style={{ "--c": `var(--stage-${st.key})` } as CSSProperties}>
                        <span className="method-stage-node">
                          <Icon name={st.icon} />
                        </span>
                        <span className="method-stage-title">
                          {st.title}
                          <span className="sr-only">{st.kind === "fixed" ? ", fixed emissions" : ", per-km emissions"}</span>
                        </span>
                        <span className="method-stage-number">{String(index + 1).padStart(2, "0")}</span>
                      </li>
                    ))}
                  </ol>
                </div>
              </div>
              <p className="method-scroll-hint">
                Scroll sideways to see all seven stages <Icon name="arrowRight" />
              </p>
              <div className="method-boundary-notes">
                <p>
                  <strong>End of life</strong>
                  <span>Cut-off approach. Recycling credits are shown separately below zero and never netted into the lifecycle total.</span>
                </p>
                <p>
                  <strong>Same boundary</strong>
                  <span>Both vehicles use matching stages, functional unit, lifetime and dataset version before a comparison is reported.</span>
                </p>
                <p>
                  <strong>Full-chain scenario</strong>
                  <span>Off in the base case. When enabled, upstream factors apply to both vehicles; the Indian upstream electricity factor must be sourced.</span>
                </p>
              </div>
            </Panel>
          </section>

          <SymbolLens.Provider value={{ lit, light }}>
            <section id="calculations" className="method-anchor" aria-label="Core calculations">
              <Panel
                title="Core calculations"
                sub="The equations describe the method and support hand checks. Production results come from the openLCA engine. Point at a symbol to find it in the other equations and the table below."
                className="method-panel"
              >
                <div className="method-equations">
                  <article className="method-equation method-equation-total">
                    <div className="method-equation-head">
                      <span>01</span>
                      <h3>Lifecycle total</h3>
                    </div>
                    <Equation text="GWP_total = GWP_mat + GWP_comp + GWP_asm + GWP_dist + GWP_use + GWP_mnt + GWP_eol">
                      <S id="gwp">
                        GWP<sub>total</sub>
                      </S>
                      <span className="m-op">=</span>
                      <StageTerm stage="materials" sub="mat" />
                      <span className="m-op">+</span>
                      <StageTerm stage="components" sub="comp" />
                      <span className="m-op">+</span>
                      <StageTerm stage="assembly" sub="asm" />
                      <span className="m-op">+</span>
                      <StageTerm stage="distribution" sub="dist" />
                      <span className="m-op">+</span>
                      <StageTerm stage="use" sub="use" />
                      <span className="m-op">+</span>
                      <StageTerm stage="maintenance" sub="mnt" />
                      <span className="m-op">+</span>
                      <StageTerm stage="end_of_life" sub="eol" />
                    </Equation>
                    <p>End-of-life credits are reported separately and sit outside this total. Each term is underlined in its stage colour, as in the charts.</p>
                  </article>
                  <article className="method-equation">
                    <div className="method-equation-head">
                      <span>02</span>
                      <h3>Electric vehicle · use</h3>
                    </div>
                    <Equation text="GWP_use,EV = Σ_y [L_y / (η_batt · k_rw) · 1/η_chg · 1/(1 − λ_T&D) · EF_grid(y)]">
                      <S id="gwp">
                        GWP<sub>use,EV</sub>
                      </S>
                      <span className="m-op">=</span>
                      <span className="m-sum">
                        Σ<sub>y</sub>
                      </span>
                      <span className="m-paren">[</span>
                      <Frac
                        n={
                          <S id="L">
                            L<sub>y</sub>
                          </S>
                        }
                        d={
                          <>
                            <S id="eta_batt">
                              η<sub>batt</sub>
                            </S>
                            <span className="m-op">·</span>
                            <S id="k_rw">
                              k<sub>rw</sub>
                            </S>
                          </>
                        }
                      />
                      <span className="m-op">·</span>
                      <Frac
                        n="1"
                        d={
                          <S id="eta_chg">
                            η<sub>chg</sub>
                          </S>
                        }
                      />
                      <span className="m-op">·</span>
                      <Frac
                        n="1"
                        d={
                          <>
                            1<span className="m-op">−</span>
                            <S id="lambda_td">
                              λ<sub>T&amp;D</sub>
                            </S>
                          </>
                        }
                      />
                      <span className="m-op">·</span>
                      <S id="ef_grid">
                        EF<sub>grid</sub>(y)
                      </S>
                      <span className="m-paren">]</span>
                    </Equation>
                    <p>Year-specific distance and grid factors include charging and transmission losses.</p>
                  </article>
                  <article className="method-equation">
                    <div className="method-equation-head">
                      <span>03</span>
                      <h3>Combustion vehicle · use</h3>
                    </div>
                    <Equation text="GWP_use,ICE = L / (FE_test · k_rw) · (EF_tailpipe + EF_WTT)">
                      <S id="gwp">
                        GWP<sub>use,ICE</sub>
                      </S>
                      <span className="m-op">=</span>
                      <Frac
                        n={<S id="L">L</S>}
                        d={
                          <>
                            <S id="fe_test">
                              FE<sub>test</sub>
                            </S>
                            <span className="m-op">·</span>
                            <S id="k_rw">
                              k<sub>rw</sub>
                            </S>
                          </>
                        }
                      />
                      <span className="m-op">·</span>
                      <span className="m-paren">(</span>
                      <S id="ef_tailpipe">
                        EF<sub>tailpipe</sub>
                      </S>
                      <span className="m-op">+</span>
                      <S id="ef_wtt">
                        EF<sub>WTT</sub>
                      </S>
                      <span className="m-paren">)</span>
                    </Equation>
                    <p>
                      Real-world adjustment is applied once; tailpipe CO<sub>2</sub> is derived from fuel properties.
                    </p>
                  </article>
                  <article className="method-equation method-equation-breakeven">
                    <div className="method-equation-head">
                      <span>04</span>
                      <h3>Breakeven distance</h3>
                    </div>
                    <Equation text="d* = (F_EV − F_ICE) / (v_ICE − v_EV)">
                      <S id="dstar">d*</S>
                      <span className="m-op">=</span>
                      <Frac
                        n={
                          <>
                            <S id="F">
                              F<sub>EV</sub>
                            </S>
                            <span className="m-op">−</span>
                            <S id="F">
                              F<sub>ICE</sub>
                            </S>
                          </>
                        }
                        d={
                          <>
                            <S id="v">
                              v<sub>ICE</sub>
                            </S>
                            <span className="m-op">−</span>
                            <S id="v">
                              v<sub>EV</sub>
                            </S>
                          </>
                        }
                      />
                    </Equation>
                    <p>Fixed lifecycle emissions are compared with distance-based emissions to find a crossover, when one exists. With a year-by-year grid or a battery replacement, the crossing is read off the cumulative curves instead, and every crossing is reported if the lines meet more than once.</p>
                    <table className="method-outcomes">
                      <caption>Five outcomes</caption>
                      <thead>
                        <tr>
                          <th scope="col">Per km</th>
                          <th scope="col">Fixed</th>
                          <th scope="col">Result</th>
                        </tr>
                      </thead>
                      <tbody>
                        {OUTCOMES.map(([km, fixed, result]) => (
                          <tr key={result}>
                            <td>{km}</td>
                            <td>{fixed}</td>
                            <th scope="row">{result}</th>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </article>
                </div>
                <p className="method-equation-note">
                  Where the published grid year and transmission-loss year differ, MOBIUS shows the year gap. AR5 and AR6 characterisation values are never mixed.
                </p>
              </Panel>
            </section>

            <section id="symbols" className="method-anchor" aria-label="Key symbols">
              <Panel title="Key symbols" sub="Inputs with a parameter code open in the Database, with their value, range and source." className="method-panel">
                <div className="table-wrap">
                  <table className="table method-symbols-table">
                    <thead>
                      <tr>
                        <th scope="col">Symbol</th>
                        <th scope="col">Meaning</th>
                        <th scope="col">Unit</th>
                        <th scope="col">In the database</th>
                      </tr>
                    </thead>
                    <tbody>
                      {SYMBOLS.map((row) => (
                        <tr key={row.id} data-lit={lit === row.id || undefined}>
                          <th scope="row">
                            <S id={row.id}>{row.sym}</S>
                          </th>
                          <td>{row.meaning}</td>
                          <td className="nowrap ink-3">{row.unit}</td>
                          <td>
                            {row.code ? (
                              <Link className="method-code" to={`/app/database?q=${row.code}`}>
                                {row.code} <Icon name="arrowRight" />
                              </Link>
                            ) : (
                              <span className="ink-3">{row.id === "ef_tailpipe" ? "Derived" : "Computed"}</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Panel>
            </section>
          </SymbolLens.Provider>

          <section id="reading" className="method-anchor" aria-label="How results are read">
            <Panel
              title="How results are read"
              sub="An LCA result is conditional on its inputs. MOBIUS shows the stages, sensitivity and data quality alongside the comparison."
              className="method-panel"
            >
              <div className="method-interpretation">
                {READING.map((r) => (
                  <Link key={r.tab} to={`/app?step=results&tab=${r.tab}`} className="method-reading" title="Opens this view of the Results after a run">
                    <Icon name={r.icon} />
                    <p>
                      <strong>{r.title}</strong>
                      <span>{r.text}</span>
                      <em>
                        Open in Results <Icon name="arrowRight" />
                      </em>
                    </p>
                  </Link>
                ))}
              </div>
              <p className="method-caveat method-reading-caveat">
                <Icon name="info" /> Any claimed EV advantage depends on the grid factor, energy efficiency, battery data and vehicle lifetime. No result is a universal verdict.
              </p>
            </Panel>
          </section>
        </div>
        <OnThisPage />
      </div>
    </Page>
  );
}
