"""One renderer for the xG model report.

A single pure function, for the reason day 14 gave: the report is read on
screen, in `reports/xg_model.md`, and by whoever audits the day's claims. Three
renderers would be three standards.

**A `Gerekçe` section is required for a loss *and* for a cheap win.**
`docs/PLAN.md` only demands a reason when the model is worse than OpenPlay. But
the reference was measured and it drifts: OpenPlay over-predicts goals by 8.2%
on 2025/26 (sum(xg)/goals = 1.082, the largest over-prediction of the twelve
seasons), so any sanely calibrated model beats it on ECE without that proving
much. Demanding a reason only for losing would let the easiest possible result
read as a success.

**The logistic coefficients are printed with a collinearity caveat, next to
LightGBM's importances.** `distance_m`, `x`, `y`, `lateral_dev` and a 16-level
`shot_zone` nearly determine one another, so a single coefficient is not an
effect size. Selling them as "the interpretable account" without saying that
would be the kind of unsupported claim day 14 built a numeric audit to catch.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

# Imported at runtime, not under TYPE_CHECKING: `XgModelRun` is a Pydantic
# model whose fields reference these, and Pydantic resolves annotations when
# the class is built.
from football_ai.ml.xg.compare import ComparableSlice, Disagreement, ModelScore, SliceDiff
from football_ai.ml.xg.data import ExclusionCounts
from football_ai.ml.xg.persist import WriteResult

ATTRIBUTION: str = "openplay (Noah Bair)"
OPENPLAY_NAME: str = "openplay"


class SeasonReference(BaseModel):
    """OpenPlay's own xG scored on one season of the modelling population."""

    season: str
    n: int
    log_loss: float
    brier: float
    xg_over_goals: float


class SelectionRow(BaseModel):
    """One candidate's score on the selection season -- never on test."""

    name: str
    selection_log_loss: float


class DriftRow(BaseModel):
    """How often a feature is flagged in one season."""

    season: str
    feature: str
    share: float


class XgModelRun(BaseModel):
    """Everything one `make train-xg` run produced."""

    scores: list[ModelScore]
    exclusions: ExclusionCounts
    split_sizes: dict[str, int]
    comparable: ComparableSlice
    slice_diffs: list[SliceDiff]
    largest_disagreements: list[Disagreement] = []
    openplay_by_season: list[SeasonReference]
    drift_table: list[DriftRow]
    shipped_model: str = ""
    shipped_digest: str = ""
    selection_ranking: list[SelectionRow] = []
    grid: list[dict[str, Any]]
    determinism_params: dict[str, Any]
    digests: dict[str, str]
    write: WriteResult
    coefficients: list[tuple[str, float]]
    importances: list[tuple[str, float]]
    duration_seconds: float

    @property
    def openplay(self) -> ModelScore | None:
        return next((s for s in self.scores if s.name == OPENPLAY_NAME), None)

    @property
    def ours(self) -> list[ModelScore]:
        return [s for s in self.scores if s.name != OPENPLAY_NAME]


def _thousands(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def _needs_reason(run: XgModelRun) -> tuple[bool, str]:
    """Does this run owe the reader an explanation, and of which kind?"""
    reference = run.openplay
    candidates = [s for s in run.ours if s.name != "baseline_rate"]
    if reference is None or not candidates:
        return False, ""
    best = min(candidates, key=lambda s: s.ece)
    if best.ece > reference.ece:
        return True, "worse"
    # A win is cheap when the reference is badly calibrated on this season.
    drift = next((r for r in run.openplay_by_season if r.season == "2526"), None)
    if drift is not None and abs(drift.xg_over_goals - 1.0) >= 0.05:
        return True, "cheap_win"
    return False, ""


def render_markdown(run: XgModelRun) -> str:
    """The whole report, as markdown."""
    out: list[str] = []
    add = out.append

    add("# Kendi xG modelimiz — Gün 18")
    add("")
    add(f"Koşu süresi: {run.duration_seconds:.1f} sn · maliyet: $0 (model çağrısı yok)")
    add("")

    add("## Popülasyon")
    add("")
    exc = run.exclusions
    add("| Adım | Satır |")
    add("| --- | --- |")
    add(f"| Ham (eng/esp/ita dışı dahil) | {_thousands(exc.raw)} |")
    add(f"| Lig dışı çıkarıldı | −{_thousands(exc.comps_dropped)} |")
    add(f"| Penaltı çıkarıldı | −{_thousands(exc.penalties)} |")
    add(f"| Seri atış çıkarıldı | −{_thousands(exc.shootouts)} |")
    add(f"| Kendi kalesine gol çıkarıldı | −{_thousands(exc.own_goals)} |")
    add(f"| **Modelleme popülasyonu** | **{_thousands(exc.kept)}** |")
    add("")
    if exc.shootouts == 0:
        add(
            "Seri atış filtresi bu üç ligde **0 satır** çıkardı — ölçüldü. Filtre "
            "duruyor çünkü başka bir veri sürümünde satır olabilir, ama bugün bir şey "
            "elemiyor."
        )
        add("")

    add("## Bölme")
    add("")
    add("| Dilim | Sezon | Şut |")
    add("| --- | --- | --- |")
    labels = {
        "train": ("Eğitim", "1415–2223"),
        "selection": ("Seçim (grid + early stopping)", "2324"),
        "calibration": ("Kalibrasyon (kalibratör fit)", "2425"),
        "test": ("Test (bir kez skorlanır)", "2526"),
    }
    for key, size in run.split_sizes.items():
        name, seasons = labels.get(key, (key, "—"))
        add(f"| {name} | {seasons} | {_thousands(size)} |")
    add("")
    add(
        "Seçim ve kalibrasyon **ayrı sezonlar**: modeli seçen satırlarda kalibratör "
        "fit etmek düzeltme sonrası ECE'yi iyimser yapar, ve ECE bu günün başlık "
        "sayısı."
    )
    add("")

    if run.selection_ranking:
        add("## Model seçimi")
        add("")
        add(
            "**Gönderilen model: `" + run.shipped_model + "`.** Seçim yalnızca "
            "**seçim sezonunun** (2324) log loss'una bakıyor; test sezonu bu "
            "kararın hiçbir yerine girmiyor. Bu bir düzeltme: önceden hangi "
            "modelin saklanacağını kodda elle yazılmış bir sabit belirliyordu "
            "(`PRIMARY_MODEL`), yani günün amacı ölçerek seçmekken seçimin "
            "kendisi ölçülmemişti. Test metriklerine göre seçmek ise model "
            "seçimini test setine taşımak olurdu — bu günün en sıkı kuralı "
            '"test bir kez skorlanır".'
        )
        add("")
        add("| Aday | Seçim sezonu log loss |")
        add("| --- | --- |")
        for row in sorted(run.selection_ranking, key=lambda r: r.selection_log_loss):
            add(f"| `{row.name}` | {row.selection_log_loss:.4f} |")
        add("")
        add(
            "`baseline_rate` ve teşhis fit'i adaylıktan hariç: biri hiçbir şutu "
            "ayırt etmiyor, diğeri zararı ölçmek için var. Ham/kalibre tercihi "
            "ampirik değil **beyan**: kalibratör 2425'te fit ediliyor, yani onu "
            "aynı sezonda ham haliyle karşılaştırmak kalibratörün gördüğü veride "
            "seçim yapmak olurdu. Kalibre edilmiş sürüm gönderiliyor çünkü "
            "günün kriteri kalibrasyon ve düzeltme ayrı tutulmuş bir sezonda "
            "fit edildi."
        )
        add("")

    add("## Sonuçlar")
    add("")
    add("| Model | n | log loss | log loss %95 | Brier | ECE | ECE %95 | Kalibre |")
    add("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for score in run.scores:
        calibrated = score.calibrator_method or "—"
        add(
            f"| {score.name} | {_thousands(score.n)} | {score.log_loss:.4f} | "
            f"{score.log_loss_ci.low:.4f}–{score.log_loss_ci.high:.4f} | "
            f"{score.brier:.5f} | {score.ece:.4f} | "
            f"{score.ece_ci.low:.4f}–{score.ece_ci.high:.4f} | {calibrated} |"
        )
    add("")
    add(
        'Aralıklar bootstrap yüzdelikleri. Aralık olmadan "karşılaştırılabilir" '
        "demek anlamsız olurdu: bu büyüklükte bir test setinde küçük farklar "
        "gürültüden ayrılamaz."
    )
    add("")

    baseline = next((s for s in run.scores if s.name == "baseline_rate"), None)
    if baseline is not None:
        real = [
            s
            for s in run.scores
            if s.name not in {"baseline_rate", OPENPLAY_NAME} and "diagnostic" not in s.name
        ]
        best_ece = min((s.ece for s in real), default=float("inf"))
        beats_real = baseline.ece < best_ece
        worst_ll = max(s.log_loss for s in run.scores)
        rank_note = (
            "tablonun en kötüsü"
            if baseline.log_loss >= worst_ll
            else f"en kötüler arasında (en kötü {worst_ll:.4f})"
        )
        add(
            "**ECE tek başına yeterli değil, ve bunun kanıtı tablonun içinde.** "
            f"`baseline_rate` ECE'de {baseline.ece:.4f} alıyor — "
            + (
                f"gerçek modellerin en iyisinden ({best_ece:.4f}) **daha düşük**. "
                if beats_real
                else f"gerçek modellerin en iyisi ({best_ece:.4f}) ile aynı mertebede. "
            )
            + "Sebep yapısal: eğitim taban oranını "
            "herkese tahmin eden bir model **tanım gereği** ortalamada doğru, tek "
            "kovaya düşer ve o kovada tahmini ile gözleneni neredeyse birebir "
            f"eşleşir. Aynı model log loss'ta {rank_note} "
            f"({baseline.log_loss:.4f}) çünkü hiçbir şutu "
            "diğerinden ayırt edemiyor. Yani kalibrasyon **ayırt ediciliği ölçmez**; "
            "iki sayı birlikte okunmak zorunda ve bu raporun hiçbir yerinde ECE "
            "yalnız başına bir model seçmek için kullanılmıyor."
        )
        add("")

    ranked = sorted(
        (s for s in run.scores if s.name not in {"openplay", "baseline_rate"}),
        key=lambda s: s.log_loss,
    )
    if len(ranked) >= 2:
        add(
            f"**Sıralama (log loss):** en iyi `{ranked[0].name}` "
            f"({ranked[0].log_loss:.4f}), en kötü `{ranked[-1].name}` "
            f"({ranked[-1].log_loss:.4f})."
        )
        linear_best = min(
            (s for s in ranked if s.name.startswith("logistic")),
            key=lambda s: s.log_loss,
            default=None,
        )
        tree_best = min(
            (s for s in ranked if s.name.startswith("lightgbm")),
            key=lambda s: s.log_loss,
            default=None,
        )
        if linear_best and tree_best and linear_best.log_loss < tree_best.log_loss:
            add("")
            add(
                "**Beklenmeyen sonuç ve geçiştirilmiyor:** temel çizgi olarak "
                f"konulan lojistik regresyon ({linear_best.log_loss:.4f}) log "
                f"loss'ta LightGBM'i ({tree_best.log_loss:.4f}) geçti. Bu günün "
                "varsayımı tersiydi — ağaç tabanlı modelin etkileşimleri "
                "yakalayıp öne geçmesi bekleniyordu. Makul açıklama: özellik "
                "kümesi ağırlıklı olarak tek-sıcak kategoriler artı düzgün bir "
                "geometrik ilişki (mesafe ve açı), ve lojistik regresyon bu "
                "biçimi doğrudan modelliyor; ağaçlar aynı pürüzsüz yüzeyi basamak "
                "fonksiyonlarıyla yaklaşmak zorunda. Bu bir açıklama, kanıt değil: "
                "kesin cevap için özellik bazlı bir ablation gerekir ve o bugünün "
                "kapsamında değil."
            )
        add("")

    add("## Kalibrasyon")
    add("")
    add("| Model | İstenen kova | Etkin kova | ECE |")
    add("| --- | --- | --- | --- |")
    for score in run.scores:
        table = score.calibration
        add(
            f"| {score.name} | {table.n_bins_requested} | "
            f"{table.n_bins_effective} | {table.ece:.4f} |"
        )
    add("")
    add(
        "**Etkin kova sayısı ayrı basılıyor çünkü istenen sayıya eşit olmak zorunda "
        "değil:** sabit tahmin üreten bir model (ör. `baseline_rate`) quantile "
        "kovalarını sessizce tek kovaya düşürür. İstenen sayıyı basıp etkin sayıyı "
        "saklamak raporda yalan bir alan olurdu."
    )
    add("")
    add(
        "**Cetvel: havuzlanmış quantile kenarları.** Kova kenarları bir kez, "
        "tüm modellerin test tahminleri **artı** OpenPlay'in `xg`'si "
        "havuzlanarak hesaplanıyor ve her modele aynısı veriliyor. Sonuç: "
        "kenarlar hiçbir model için eşit-sayılı değil — bazı kovalarda birkaç "
        "satır, bazılarında binlerce var. Bu bilinçli; her modelin kendi "
        "quantile'ını alması keskin ve kör modelleri farklı cetvellerle ölçmek "
        "olurdu ve ECE'leri karşılaştırılamaz hale gelirdi. Düzgün [0,1] ızgara "
        "ise tahminlerin neredeyse tamamı 0,4'ün altında olduğu için kovaların "
        "çoğunu boş bırakırdı."
    )
    add("")
    for score in run.scores:
        add(f"### {score.name} — kova dökümü")
        add("")
        add("| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |")
        add("| --- | --- | --- | --- | --- |")
        for b in score.calibration.bins:
            add(
                f"| {b.lower:.4f}–{b.upper:.4f} | {_thousands(b.n)} | "
                f"{b.observed_goals} | {b.expected_goals:.1f} | {b.mean_predicted:.4f} |"
            )
        add("")

    add("## OpenPlay karşılaştırması")
    add("")
    add(
        f"Her iki model aynı satırlarda skorlandı: **{_thousands(run.comparable.n_scored)}** "
        f"şut. OpenPlay'in `xg`'si olmayan **{run.comparable.n_dropped_null_xg}** şut "
        "karşılaştırmadan düştü (eğitimde kaldılar — hedef `is_goal` ve o dolu)."
    )
    add("")
    add("### Toplam gol mutabakatı")
    add("")
    add("| Model | Toplam tahmin | Gerçekleşen | Fark |")
    add("| --- | --- | --- | --- |")
    for score in run.scores:
        if score.actual_goals:
            ratio = score.predicted_goals / score.actual_goals
            add(
                f"| {score.name} | {score.predicted_goals:.1f} | {score.actual_goals} | "
                f"%{(ratio - 1) * 100:+.1f} |"
            )
    add("")
    add(
        "**Bu tablo bizi de bağlıyor, yalnız referansı değil.** OpenPlay'in "
        "2025/26'da golleri fazla tahmin ettiğini söylemek, aynı yönde fazla "
        "tahmin eden kendi modellerimizi yazmadan yapılırsa seçici alıntı olur. "
        "Yukarıdaki fark kolonu her model için aynı hesapla basılıyor."
    )
    add("")

    reference = run.openplay
    if reference is not None:
        overlapping = [
            s.name
            for s in run.scores
            if s.name not in {"baseline_rate", OPENPLAY_NAME}
            and "diagnostic" not in s.name
            and s.ece_ci.high >= reference.ece_ci.low
        ]
        if overlapping:
            add(
                "**Kalibrasyon üstünlüğü her modelde net değil ve aralıklar bunu "
                "söylüyor.** Aşağıdaki modellerin ECE %95 aralığı OpenPlay'in "
                f"aralığıyla ({reference.ece_ci.low:.4f}–{reference.ece_ci.high:.4f}) "
                'çakışıyor, yani onlar için "OpenPlay\'i geçtik" demek '
                f"desteklenmiyor: {', '.join(f'`{n}`' for n in overlapping)}. "
                "Çakışmayan modellerde bile ayrışma kıl payı olabilir; nokta "
                "tahminlerini aralıklarına bakmadan sıralamak bu raporun "
                "yapmadığı şey."
            )
            add("")

    add("### Referansın kendisi 12 sezonda")
    add("")
    add("| Sezon | n | log loss | Brier | Σxg / gol |")
    add("| --- | --- | --- | --- | --- |")
    for row in run.openplay_by_season:
        add(
            f"| {row.season} | {_thousands(row.n)} | {row.log_loss:.4f} | "
            f"{row.brier:.5f} | {row.xg_over_goals:.3f} |"
        )
    add("")
    add(
        "**Örneklem-içi avantaj kanıtı yok.** OpenPlay'in tüm sezonlarda tek bir "
        "`xg_model` etiketi var, bu yüzden 2025/26'yı görmüş olabileceği düşünülmüştü; "
        "görmüş olsaydı o sezonun **en iyi** sezonu olmasını beklerdik, değil. "
        "Ölçüm bunun yerine başka bir şey gösteriyor: referans 2025/26'da golleri "
        "fazla tahmin ediyor."
    )
    add("")

    needs_reason, kind = _needs_reason(run)
    if needs_reason:
        add("### Gerekçe")
        add("")
        if kind == "worse":
            add(
                "Modelimiz OpenPlay'in ECE'sini geçemedi. Bu kabul edilebilir bir "
                "sonuç ama sebepsiz bırakılamaz; aşağıdaki fark analizi ve özellik "
                "kayması tablosu hangi dilimlerde ve neden ayrıldığımızı gösteriyor."
            )
        else:
            add(
                "Modelimiz ECE'de OpenPlay'i geçti, **ama bu kolay bir kazanç**: "
                "referans bu test sezonunda golleri belirgin şekilde fazla tahmin "
                "ediyor (yukarıdaki Σxg/gol), yani düzgün kalibre edilmiş herhangi "
                "bir model onu bu metrikte geçer. Kazanç modelin iyiliğinin kanıtı "
                "değil; asıl kanıt log loss ve dilim bazlı davranış."
            )
        add("")

    add("## Fark analizi")
    add("")
    add(
        "| Boyut | Seviye | n | n (OpenPlay) | Bizim ort. | OpenPlay ort. | "
        "Gözlenen oran | Kapsam |"
    )
    add("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for diff in run.slice_diffs:
        add(
            f"| {diff.dimension} | {diff.level} | {_thousands(diff.n)} | "
            f"{_thousands(diff.n_openplay)} | "
            f"{diff.mean_ours:.4f} | {diff.mean_openplay:.4f} | "
            f"{diff.observed_rate:.4f} | {diff.scope} |"
        )
    add("")
    add(
        "`insufficient` işaretli dilimler yorumlanmaz: bu proje 900 dakika ve n < 20 "
        "eşiklerinin altında başka hiçbir yerde rapor vermiyor, fark analizi de "
        "istisna değil. Sayıları yine de basılıyor, çünkü ne kadar ince olduğunu "
        "saklamak eşiği gizlemek olurdu."
    )
    add("")

    if run.largest_disagreements:
        add("### En büyük anlaşmazlıklar")
        add("")
        add("| Bizim | OpenPlay | Gol? | Bölge | Vücut | Örüntü | Mesafe (m) |")
        add("| --- | --- | --- | --- | --- | --- | --- |")
        for row in run.largest_disagreements:
            add(
                f"| {row.ours:.3f} | {row.openplay:.3f} | "
                f"{'evet' if row.is_goal else 'hayır'} | {row.shot_zone} | "
                f"{row.body_part} | {row.play_pattern} | {row.distance_m:.1f} |"
            )
        add("")

    add("### Lojistik katsayılar ve LightGBM önemleri")
    add("")
    add("| Özellik | Lojistik katsayı (standartlaştırılmış) |")
    add("| --- | --- |")
    for name, value in run.coefficients[:15]:
        add(f"| {name} | {value:+.4f} |")
    add("")
    add("| Özellik | LightGBM kazanç önemi |")
    add("| --- | --- |")
    for name, value in run.importances[:15]:
        add(f"| {name} | {value:.1f} |")
    add("")
    add(
        "**Katsayılar tek tek etki büyüklüğü olarak okunamaz:** `distance_m`, `x`, "
        "`y`, `lateral_dev` ve 16 seviyeli `shot_zone` birbirini neredeyse "
        "belirliyor, yani özellikler **eşdoğrusal**. Yön bilgisi anlamlı, büyüklük "
        "paylaşımı değil. LightGBM önemleri bu yüzden yanına basılıyor."
    )
    add("")

    add("## Özellik kayması")
    add("")
    add("| Sezon | Özellik | İşaretlenme oranı |")
    add("| --- | --- | --- |")
    for row in run.drift_table:
        add(f"| {row.season} | {row.feature} | %{row.share * 100:.2f} |")
    add("")
    add(
        "Kolonların hepsi 12 sezonda %100 dolu, ama **doluluk dağılım değil**: "
        "`is_one_on_one` dokuz eğitim sezonunun yedisinde neredeyse hiç "
        "işaretlenmemiş, test sezonunda ise belirgin. Yakınlık ablation'ı "
        '(`lightgbm_recency`) bu yüzden var: "daha çok veri mi, daha benzer veri mi?"'
    )
    add("")

    add("## Üretilebilirlik")
    add("")
    add("| Model | Tahmin digest'i |")
    add("| --- | --- |")
    for name, digest in run.digests.items():
        add(f"| {name} | `{digest}` |")
    add("")
    add(f"LightGBM determinizm ayarları: `{run.determinism_params}`")
    add("")
    add("Taranan grid:")
    add("")
    for candidate in run.grid:
        add(f"- `{candidate}`")
    add("")
    add(
        f"Tahminlerin veritabanına yazılması: **{run.write.status}** "
        f"({run.write.rows} satır, model `{run.write.model_name}`, "
        f"sürüm `{run.write.model_version}`)."
        + (f" Yetim satır: {run.write.orphans}." if run.write.orphans is not None else "")
        # The digest is what makes "the stored rows hold the vector their label
        # names" checkable from the report. It was not checkable, and it was
        # wrong: two runs stored the raw `lightgbm` vector under a label saying
        # `lightgbm_big_chance_calibrated`. Row counts and the orphan count both
        # looked healthy throughout, because neither reads the column's values.
        + (f" Saklanan vektörün digest'i: `{run.shipped_digest}`." if run.shipped_digest else "")
        + (f" Ayrıntı: {run.write.detail}" if run.write.detail else "")
    )
    add("")

    add("## Sınırlamalar")
    add("")
    add(
        "- Model **ürüne bağlı değil**. OpenPlay'in `openplay_xg_v1`'i kanonik "
        "kalıyor; raporlardaki, metriklerdeki ve benzerlik vektörlerindeki hiçbir "
        "sayı bu modelden okunmuyor."
    )
    add(
        "- Eğitim penceresinde ölçülmüş kovaryat kayması var (yukarıdaki tablo); "
        "dokuz sezon eşit ağırlıkla eğitiliyor."
    )
    add("- Katsayılar eşdoğrusallık nedeniyle tek tek yorumlanamaz; yön evet, büyüklük hayır.")
    add(
        "- Penaltılar, seri atışlar ve kendi kalesine goller popülasyon dışında, "
        "yani bu sayılar **açık oyun şutları** hakkında."
    )
    add(
        "- Karşılaştırma OpenPlay'in `xg`'si olan satırlarla sınırlı; iki payda "
        "yukarıda ayrı basıldı."
    )
    add("")
    add(f"Veri: {ATTRIBUTION}, CC-BY 4.0.")
    add("")

    return "\n".join(out)
