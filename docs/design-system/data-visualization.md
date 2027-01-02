# Data visualization grammar — first slice

Kanso: one analytical question per chart. Ma: space for labels and values. Shibui: semantic colors and restrained marks. Seijaku: no entrance animation. Fukinsei: prominent wide trends with logical reading order. Yūgen: reveal exact values without hiding essential interpretation.

Use TimeSeriesChart for ordered counts/durations; pass stable observation keys, full display names, optional short ticks, explicit unit, optional good subset and contextual detail. Null observations are unavailable (not zero). A valid zero-result search may use zeroMarker. Use current for an incomplete period. The plot uses a common zero baseline and graduated reference ticks, width-aware date ticks, and exact values in a native select and toggleable table. Its visual layer is aria-hidden; no interactive focusable descendants inside. RankedBarChart preserves visible counts, shares and route buttons and scales without a minimum nonzero bar width. Independent populations are text counts, never funnel geometry.

Tokens are local aliases of the existing theme roles in charts.css, resolved where rendered: primary info, muted steel, highlight positive, axes text-secondary, grid line-hair, baseline line-strong, incomplete marker text-secondary, focus focus. Verify real composite contrast across themes; no WCAG compliance claim. Native select and table work with keyboard and touch. At narrow widths labels thin while all marks and values remain. No silent aggregation. Future engine must preserve these semantics and tests. No new fonts, theme, network or data collection.

90-day daily plots optionally switch to explicitly labeled Monday–Sunday sums; the daily data table is never aggregated. Missing or invalid days make that weekly sum unavailable. The first and last partial buckets are marked. ISO date-only strings are formatted as local calendar dates rather than UTC timestamps.


Hover previews an observation. Leaving restores the pin. Click, tap or use the native selector
to pin a value. The four run charts share one run selection and use independent scales.
Applications keeps the count in its compact selector and excludes undated records. Discovery
uses a solid baseline mark for a completed search with zero additions and a cross for no search.
The matches trend shows the Good or Strong subset at the baseline. The full height counts all
new matches. The company ranking below it always describes currently open matches.
