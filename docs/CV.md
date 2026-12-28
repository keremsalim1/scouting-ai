# CV bullets

Every figure comes from [reports/exit_criteria.md](../reports/exit_criteria.md)
or the report it names. Most are single runs on small samples: be ready to give
the count behind the percentage.

## English

**Football Intelligence AI** (personal project, 2026) · Python, PostgreSQL/pgvector, LangGraph, FastAPI, Docker, GitHub Actions

- Built an AI scouting platform over 1,140 matches and 1.08M passes from three leagues, answering plain-language questions with an agent that chooses among six tools (right tool in 29 of 30 benchmark tasks).
- Built a text-to-SQL pipeline guarded by a parser allowlist and a read-only database role: 34 of 36 benchmark questions correct, no harmful query from 30 adversarial prompts.
- Designed reports in which the language model writes no figures; an independent check recomputed 1,900 values from raw match rows with no mismatch.
- Built hybrid retrieval with reranking over a cited knowledge base (recall@5 94% on 50 questions) and measured when it should decline to answer.
- Trained an expected-goals model on nine seasons and tested it on 28,016 shots from an unseen one: log loss 0.250 against the data provider's 0.275.
- Put model evaluations in CI as a merge gate, and showed that a per-question check catches a broken prompt that the accuracy threshold let through.

## Türkçe

**Football Intelligence AI** (kişisel proje, 2026) · Python, PostgreSQL/pgvector, LangGraph, FastAPI, Docker, GitHub Actions

- Üç ligden 1.140 maç ve 1,08 milyon pas üzerinde çalışan, düz dille sorulan soruları altı araç arasından seçim yapan bir ajanla cevaplayan yapay zekâ destekli scouting platformu geliştirdim (30 görevin 29'unda doğru araç).
- İzinli sorgu listesi ve salt okunur veritabanı rolüyle korunan bir text-to-SQL hattı kurdum: 36 sorunun 34'ü doğru, 30 saldırgan istemde zararlı sorgu yok.
- Dil modelinin sayı yazmadığı raporlar tasarladım; bağımsız bir denetim 1.900 değeri ham maç satırlarından yeniden hesapladı ve hiçbir fark bulmadı.
- Kaynak gösteren bir bilgi tabanı üzerinde yeniden sıralamalı hibrit arama kurdum (50 soruda recall@5 %94) ve sistemin ne zaman cevap vermemesi gerektiğini ölçtüm.
- Dokuz sezonla eğittiğim gol beklentisi (xG) modelini, görmediği bir sezonun 28.016 şutunda test ettim: log loss 0,250, veri sağlayıcısınınki 0,275.
- Model değerlendirmelerini CI'da birleştirme koşulu yaptım; doğruluk eşiğinin kaçırdığı bozuk bir istemi soru bazlı kontrolün yakaladığını gösterdim.

## Likely interview questions

- **What failed?** The original similarity target: 70.7% against 90%. Central midfield roles overlap in this data. Cloud hosting was also not done.
- **Is your xG model better than the provider's?** It separates goals from misses better. Before calibration it overestimates total goals more, and the application still uses the provider's values.
- **How do you know the evaluation is right?** Several times it was not; the largest text-to-SQL gain came from fixing the judge. See D-029, D-042 and D-052 in [DECISIONS.md](../DECISIONS.md).
