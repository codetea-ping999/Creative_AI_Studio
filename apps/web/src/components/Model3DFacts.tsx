import { createOutputUrl } from "../studioClient";
import { formatDimensions, readModel3DFacts } from "../lib/model3d";
import { useT } from "../i18n";

type Model3DFactsPanelProps = {
  metadata: Record<string, unknown> | null | undefined;
  outputPath: string | null;
};

/**
 * Mesh facts and the GLB download for a 3D asset. The stage shows the PNG
 * preview; the GLB itself opens in any 3D viewer (Blender, macOS Preview).
 */
export function Model3DFactsPanel({ metadata, outputPath }: Model3DFactsPanelProps) {
  const t = useT();
  const facts = readModel3DFacts(metadata);
  const glbUrl = createOutputUrl(outputPath);

  return (
    <section className="form-section model3d-facts" aria-labelledby="model3d-facts-title">
      <div className="form-section__header">
        <div>
          <h3 id="model3d-facts-title">{t("3D の情報")}</h3>
          <p>{t("プレビューは静止画です。GLB は Blender などの 3D ビューアで開けます。")}</p>
        </div>
        {glbUrl ? (
          <a className="secondary-button" href={glbUrl} download>
            {t("GLB をダウンロード")}
          </a>
        ) : null}
      </div>
      {facts ? (
        <>
          <div className="metadata-grid">
            <div className="metadata-item">
              <span>{t("形式")}</span>
              <strong>{facts.format.toUpperCase()}</strong>
            </div>
            <div className="metadata-item">
              <span>{t("ポリゴン数")}</span>
              <strong>{facts.triangleCount.toLocaleString()}</strong>
            </div>
            <div className="metadata-item">
              <span>{t("頂点数")}</span>
              <strong>{facts.vertexCount.toLocaleString()}</strong>
            </div>
            <div className="metadata-item">
              <span>{t("大きさ（幅×高さ×奥行き）")}</span>
              <strong>{formatDimensions(facts.dimensions)}</strong>
            </div>
            <div className="metadata-item">
              <span>{t("マテリアル / テクスチャ")}</span>
              <strong>
                {facts.materialCount} / {facts.textureCount}
              </strong>
            </div>
            <div className="metadata-item">
              <span>{t("検証")}</span>
              <strong>{facts.valid ? t("✓ 問題なし") : t("! 問題あり")}</strong>
            </div>
          </div>
          {facts.errors.length + facts.warnings.length > 0 ? (
            <ul className="model3d-facts__notes">
              {facts.errors.map((message) => (
                <li key={`e-${message}`} className="error-banner" role="alert">
                  {message}
                </li>
              ))}
              {facts.warnings.map((message) => (
                <li key={`w-${message}`}>{message}</li>
              ))}
            </ul>
          ) : null}
        </>
      ) : (
        <p className="sidebar-copy">{t("3D の情報が記録されていません。")}</p>
      )}
    </section>
  );
}
