# India Global Shock Monitor: Metrics and Evaluation

*Role focus: Product Analyst. The project has no users, so this document covers how each analytical feature was defined and evaluated offline. It makes no claims about usage.*

## 1. Metric definitions
| Question | Metric | Defined as |
|---|---|---|
| Was a day unusual? | Shock flag | A move large relative to recent volatility (volatility-scaled rule) |
| How big was an event's impact? | Event-window return | Sector or stock return over a window around each of 26 known shocks |
| How fast did it recover? | Recovery time | Trading days to return to the pre-event level |
| How sensitive is a stock to oil? | Oil beta | Regression coefficient of weekly stock return on weekly Brent return (624 weeks) |
| Is a sector at risk of turbulence? | Turbulence score | Classifier output predicting high volatility ahead |
| How concentrated are imports? | Supplier share and HHI | Share of crude import value by country, and the Herfindahl-Hirschman Index |

## 2. Offline evaluation
| Model | Baseline | Result |
|---|---|---|
| Shock detection | Isolation Forest vs volatility-scaled rule | Rule performed better; kept the rule |
| Turbulence classifier | Persistence rule ("tomorrow is like today") | Test AUC 0.70 |
| Direction classifier | Random | No better than random; not shipped |

Evaluation uses a held-out test period, so the models are not scored on data they trained on.

## 3. What this shows
- Every feature was compared against a simple baseline before being kept.
- A negative result (direction) was reported, not hidden.

## 4. What I would instrument if this had users (plan only, nothing implemented)
- **Funnel:** open the app, view a page, change a filter, open the method page.
- **Retention:** return visits within 7 and 30 days.
- **Experiment idea:** whether showing the method summary above the chart changes how often users open the method page. This would need enough users for a valid test, and the project currently has none.

## 5. Limits
- No user data, so nothing here measures product usage.
- Metrics are about model and data quality only.
