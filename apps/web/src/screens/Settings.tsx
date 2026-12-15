import { useState } from "react";
import { api } from "../api/client";
import { useAction } from "../api/hooks";
import type { Settings as SettingsData } from "../api/types";
import { ActionError, Confirm, Panel } from "../components/DeskUI";
import { MAX_NOTE_LENGTH, PERCENT, ZERO } from "../constants";
export function SettingsScreen({ settings }: { settings: SettingsData }) {
  const action = useAction();
  const [reason, setReason] = useState("");
  const [confirm, setConfirm] = useState(false);
  return (
    <>
      <ActionError error={action.error} />
      <Panel title="Enforcement limits">
        <form
          key={`${settings.enforcement_mode}-${settings.preauth_max_reduction_pct}`}
          onSubmit={(e) => {
            e.preventDefault();
            const values = new FormData(e.currentTarget);
            action.mutate(() =>
              api.updateSettings({
                enforcement_mode: values.get(
                  "mode",
                ) as SettingsData["enforcement_mode"],
                preauth_max_reduction_pct: Number(values.get("preauth")),
              }),
            );
          }}
        >
          <div className="form-grid">
            <label>
              Enforcement mode
              <select name="mode" defaultValue={settings.enforcement_mode}>
                <option value="off">Off</option>
                <option value="suggest">Suggest</option>
                <option value="auto" disabled>
                  Auto · server permission unknown
                </option>
              </select>
            </label>
            <label>
              Preauthorized reduction, percent
              <input
                type="number"
                name="preauth"
                min={ZERO}
                max={PERCENT}
                required
                defaultValue={settings.preauth_max_reduction_pct}
              />
            </label>
          </div>
          <p className="muted">
            Auto is unavailable here because the API does not expose its server
            authorization flag. Only bounded simulated reductions can execute;
            MANUAL is never reduced.
          </p>
          <button className="primary" disabled={action.isPending}>
            Save settings
          </button>
        </form>
      </Panel>
      <Panel title="Account kill switch">
        <p className={settings.kill_switch ? "negative" : "muted"}>
          {settings.kill_switch
            ? "Enabled · simulated approvals blocked."
            : "Off · simulated approvals remain subject to review."}
        </p>
        <label>
          Kill reason
          <input
            value={reason}
            maxLength={MAX_NOTE_LENGTH}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Reason for this change"
          />
        </label>
        <button
          className="danger"
          disabled={action.isPending}
          onClick={() => setConfirm(true)}
        >
          {settings.kill_switch ? "Disable kill switch" : "Enable kill switch"}
        </button>
      </Panel>
      <Panel title="Guardian Gate">
        <p className="notice">Advisory · no order sent.</p>
        <p>
          No server-side Gate tester is available. Signing secrets never belong
          in the browser.
        </p>
        <p className="muted">
          Check individual strategy activity in My strategies.
        </p>
      </Panel>
      {confirm ? (
        <Confirm
          title="Change kill switch"
          label="Confirm kill switch"
          busy={action.isPending}
          onCancel={() => setConfirm(false)}
          onConfirm={() =>
            action.mutate(
              async () => {
                const updated = await api.kill(!settings.kill_switch, reason);
                setConfirm(false);
                return updated;
              },
              { onError: () => setConfirm(false) },
            )
          }
        >
          <p>
            {settings.kill_switch
              ? "Clear the kill switch for simulated approvals?"
              : "Block simulated approvals for the shared paper account?"}
          </p>
          <p>Reason: {reason || "No reason supplied"}</p>
        </Confirm>
      ) : null}
    </>
  );
}
