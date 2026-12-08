import { Panel, Badge, HelpIcon, ClipboardCheckIcon, ShieldIcon, KeyboardIcon } from "../components";
import { SHORTCUT_REFERENCE } from "../shell/shortcuts";

/** Help & shortcuts reference. Wording stays strictly factual about capabilities. */
export function HelpWorkspace() {
  return <div className="ovf-stack">
    <section className="ovf-page-head">
      <div>
        <p className="ovf-eyebrow">Help</p>
        <h2>Shortcuts, workflow & safety</h2>
        <p className="ovf-lede">A quick reference for moving around OJU Video Forge and the human-review boundaries every output passes through.</p>
      </div>
      <Badge variant="neutral">{SHORTCUT_REFERENCE.length} shortcuts</Badge>
    </section>

    <div className="ovf-grid ovf-grid-2">
      <Panel title="Keyboard shortcuts" padding="md" icon={<KeyboardIcon size={16} />}>
        <table className="ovf-table" aria-label="Keyboard shortcuts">
          <thead><tr><th>Shortcut</th><th>Action</th></tr></thead>
          <tbody>
            {SHORTCUT_REFERENCE.map((shortcut) => <tr key={shortcut.keys}>
              <td><kbd className="ovf-kbd">{shortcut.keys}</kbd></td>
              <td>{shortcut.description}</td>
            </tr>)}
          </tbody>
        </table>
      </Panel>

      <Panel title="Workflow" subtitle="From a recording to an approved deliverable" padding="md" icon={<HelpIcon size={16} />}>
        <ol className="ovf-stack-sm" style={{ paddingLeft: "var(--space-5)", color: "var(--color-text-secondary)", fontSize: "var(--font-size-sm)" }}>
          <li><strong>Import</strong> a recording in the Media Library.</li>
          <li><strong>Narrate</strong> it in the Narration Studio, or <strong>generate</strong> a clip in the AI Video Studio, or <strong>edit a timeline</strong> of clips.</li>
          <li>Follow the render/generation progress in the <strong>Production Queue</strong>.</li>
          <li>Approve procedure/spec, script, and the final video in the <strong>Review Center</strong>.</li>
          <li>Download the approved output from <strong>Finished Creations</strong>.</li>
        </ol>
      </Panel>
    </div>

    <Panel title="Human review boundaries" subtitle="Three separate decisions, never automated" padding="md" icon={<ClipboardCheckIcon size={16} />}>
      <ul className="ovf-stack-sm" style={{ paddingLeft: "var(--space-5)", color: "var(--color-text-secondary)", fontSize: "var(--font-size-sm)" }}>
        <li><strong>Procedure / evidence</strong> — extracted steps must be reviewed before any training draft is generated.</li>
        <li><strong>Training script</strong> — the exact script revision must be approved before a narration can be rendered.</li>
        <li><strong>Final video</strong> — the rendered artifact's checksum must be verified by a reviewer before it is a deliverable.</li>
      </ul>
      <p className="ovf-notice ovf-notice-info" style={{ marginTop: "var(--space-4)" }}>
        <ShieldIcon size={16} />
        <span>An agent or a bot service cannot record an approval against real content. This is enforced by the API, not just the interface.</span>
      </p>
    </Panel>
  </div>;
}
