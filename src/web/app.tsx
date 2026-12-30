import { useRef, useState } from "react";

const example = "I got a duplicate charge while paying for my items";

type Finding = {
  problem: string;
  fix: string;
  file?: string;
  patch?: string;
  verified: boolean;
  verification?: string;
};

type Experiment = { summary?: Finding; error?: string };

export default function App() {
  const [description, setDescription] = useState("");
  const [sending, setSending] = useState(false);
  const [message, setMessage] = useState("");
  const [finding, setFinding] = useState<Finding | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const canSubmit = description.trim().length > 0;

  const report = { description: description.trim() };

  async function submitIncident() {
    if (!canSubmit || sending) return;
    setSending(true);
    setFinding(null);
    setMessage("Investigating the incident and running ShopLab experiments…");
    try {
      const response = await fetch("/api/incidents", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(report),
      });
      const result = await response.json();
      if (!response.ok) {
        setMessage(result.error || "Could not submit the incident.");
      } else {
        const results: Experiment[] = result.experiment_results;
        // The backend returns hypotheses in descending confidence order.
        const summary = results.find(run => run.summary?.problem)?.summary;
        if (summary) {
          setFinding(summary);
          setMessage("");
        } else if (results.length && results.every(run => run.error)) {
          setMessage("ShopLab could not run the experiments. Try again before drawing conclusions.");
        } else {
          setMessage("ShopLab could not confirm the cause or verify a fix. Add the approximate time, affected item, or steps leading up to the problem.");
        }
      }
    } catch {
      setMessage("Could not complete the request. Check the API server.");
    } finally {
      setSending(false);
    }
  }

  function downloadReport() {
    const file = new Blob([JSON.stringify({ ...report, summary: finding ?? undefined }, null, 2)], {
      type: "application/json",
    });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(file);
    link.download = "ShopLab-incident.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  return (
    <>
      <header>
        <div className="brand">
          <svg width="34" height="34" viewBox="0 0 34 34" aria-hidden="true">
            <rect width="34" height="34" rx="10" fill="#6643df" />
            <path d="M5 18h6l4-10 5 18 3-8h6" stroke="white" strokeWidth="2.4"
              fill="none" strokeLinejoin="round" strokeLinecap="round" />
          </svg>
          ReproIQ
        </div>
        <div className="repository">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M5 19V5a2 2 0 0 1 2-2h12v18H7a2 2 0 0 1 0-4h12M9 7h5" />
          </svg>
          <span>ShopLab</span>
        </div>
      </header>
      <main>
        <form onSubmit={(event) => {
          event.preventDefault();
          submitIncident();
        }}>
          <div className="intro">
            <svg className="signal" viewBox="0 0 220 100" aria-hidden="true">
              <path d="M0 53h58l9-12 12 25 17-51 19 70 16-47 9 15h80" />
              <circle cx="96" cy="15" r="5" />
            </svg>
            <h1>Report an incident</h1>
            <p>Describe what happened and what you expected.</p>
          </div>
          <div className="fields">
            <div className="row">
              <label htmlFor="description">Incident description</label>
              {!description && (
                <button type="button" className="example" onClick={() => {
                  setDescription(example);
                  input.current?.focus();
                }}>
                  Use example
                </button>
              )}
            </div>
            <textarea
              ref={input}
              id="description"
              required
              rows={8}
              maxLength={8000}
              value={description}
              readOnly={sending}
              onChange={(event) => {
                setDescription(event.target.value);
                setFinding(null);
                setMessage("");
              }}
              placeholder="Describe what you did, what you expected, and what happened instead. Include any error messages you saw."
              aria-describedby="hint"
            />
            <div className="row hint">
              <span id="hint">Leave out passwords, tokens and personal data.</span>
              <span>{description.length.toLocaleString()} characters</span>
            </div>
            {message && <p role="status">{message}</p>}
            {finding && (
              <section className="finding" role="status" aria-label="Incident summary">
                <h2>What went wrong</h2>
                <p>{finding.problem}</p>
                <h2>Recommended fix</h2>
                <p>{finding.fix}</p>
                {finding.patch && (
                  <>
                    <div className="row patch-header">
                      <code>{finding.file}</code>
                      <a download="shoplab.patch"
                        href={`data:text/plain;charset=utf-8,${encodeURIComponent(finding.patch)}`}>
                        Download patch
                      </a>
                    </div>
                    <pre className="patch" tabIndex={0} aria-label="Proposed code changes">
                      {finding.patch.trimEnd().split("\n").slice(2).map((line, index) => (
                        <span key={index} className={line.startsWith("+") ? "added" :
                          line.startsWith("-") ? "removed" : line.startsWith("@@") ? "location" : ""}>
                          {line + "\n"}
                        </span>
                      ))}
                    </pre>
                  </>
                )}
                <p className="verification">
                  {finding.verified
                    ? <><strong>Patch verified in a temporary copy.</strong> {finding.verification}</>
                    : "This recommendation has not been verified in ShopLab."}
                </p>
              </section>
            )}
          </div>
          <footer>
            <button type="button" className="example" onClick={downloadReport} disabled={!canSubmit}>
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5" />
              </svg>
              Download report
            </button>
            <button type="submit" disabled={!canSubmit || sending}>
              {sending ? "Sending…" : "Submit incident"}
            </button>
          </footer>
        </form>
      </main>
    </>
  );
}
