type Translate = (key: string, vars?: Record<string, string | number>) => string;

type SiteRow = { id: string; name: string; code: string; is_active: boolean };

export type SupplyMap = Record<string, string[]>;

type Props = {
  sites: SiteRow[];
  supply: SupplyMap;
  saving: boolean;
  onChange: (next: SupplyMap) => void;
  t: Translate;
};

/**
 * Multisite: which sites supply each point of sale (reception site, a kitchen preparing for the others).
 * A point then sees their lots in Traccia and names them on its labels. A single restaurant has nothing to set:
 * the table is not shown. Saved by the traceability settings panel (relation Site.supplied_by, M1).
 */
export function SiteSupplyTable({ sites, supply, saving, onChange, t }: Props) {
  const active = sites.filter((site) => site.is_active);
  if (active.length < 2) return null;

  function toggle(pointId: string, sourceId: string, on: boolean) {
    const current = supply[pointId] ?? [];
    onChange({ ...supply, [pointId]: on ? [...current, sourceId] : current.filter((id) => id !== sourceId) });
  }

  return (
    <>
      <h3>{t("supply.title")}</h3>
      <table className="data-table">
        <thead>
          <tr>
            <th>{t("supply.point")}</th>
            <th>{t("supply.suppliedBy")}</th>
          </tr>
        </thead>
        <tbody>
          {active.map((point) => (
            <tr key={point.id}>
              <td>{point.name}</td>
              <td className="check-group">
                {active
                  .filter((source) => source.id !== point.id)
                  .map((source) => (
                    <label key={source.id} className="checkline">
                      <input
                        type="checkbox"
                        disabled={saving}
                        checked={(supply[point.id] ?? []).includes(source.id)}
                        onChange={(event) => toggle(point.id, source.id, event.target.checked)}
                      />{" "}
                      {source.name}
                    </label>
                  ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted">{t("supply.help")}</p>
    </>
  );
}
