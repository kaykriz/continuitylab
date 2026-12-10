import { useState } from "react";
import { api } from "../api";
import { useFetch } from "../hooks";
import { Panel, Loading, ErrorState, EmptyState } from "../components";
import ContractBuilder, { LoadedContract } from "../contract-builder/ContractBuilder";

export default function Contracts() {
  const contracts = useFetch(() => api.contracts(), []);
  const [loaded, setLoaded] = useState<LoadedContract | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const list = contracts.data || [];

  const loadContract = async (id: string) => {
    setLoadError(null);
    try {
      // Load the stored contract file so the builder shows the real rules;
      // fall back to a template prefill if the file cannot be fetched.
      const stored = await api.getContractFile(id);
      setLoaded({ data: stored, nonce: Date.now() });
    } catch (e) {
      const entry = list.find((c) => c.contract_id === id);
      setLoaded({
        data: {
          schema: "cl-contract/1",
          contract_id: id,
          title: entry?.title || id,
          description: "",
          rules: [],
          waivers: [],
        },
        nonce: Date.now(),
      });
      setLoadError(
        `Could not load ${id} (${e instanceof Error ? e.message : String(e)}); ` +
          "started a blank contract with this id instead."
      );
    }
  };

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Contracts</h1>
          <div className="muted">
            Declarative behavioural contracts — build them visually, validated live by the
            strict <code>cl-contract/1</code> schema, never executed
          </div>
        </div>
      </header>

      <div className="two-col">
        <Panel title={`Registered contracts (${list.length})`}>
          {contracts.loading ? (
            <Loading />
          ) : contracts.error ? (
            <ErrorState message={contracts.error} />
          ) : list.length === 0 ? (
            <EmptyState>
              No contracts yet. Build one with the editor, or drop a <code>cl-contract/1</code>{" "}
              JSON file into <code>contracts/</code>.
            </EmptyState>
          ) : (
            <table className="table">
              <thead><tr><th>id</th><th>title</th><th>rules</th><th>status</th></tr></thead>
              <tbody>
                {list.map((c) => (
                  <tr key={c.contract_id} className="clickable" onClick={() => loadContract(c.contract_id)}>
                    <td className="mono">{c.contract_id}</td>
                    <td>{c.title}</td>
                    <td>{c.rule_count}</td>
                    <td>{c.valid ? <span className="green">valid</span> : <span className="red" title={c.error}>invalid</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <div className="field-hint muted">Select a row to load it into the builder.</div>
        </Panel>

        <Panel title="Contract builder">
          {loadError && (
            <div className="warn-box" role="alert">{loadError}</div>
          )}
          <ContractBuilder onSaved={contracts.reload} loaded={loaded} />
        </Panel>
      </div>
    </div>
  );
}