# Note on earlier COMPATIBLE and DEFAULT runs (29 Nov 2026)

Owner ruling of 29 Nov 2026. This note changes no frozen file, forecast,
prediction or freeze, and no earlier receipt or label is rewritten.

Earlier runs used the labels COMPATIBLE (MKL_CBWR=COMPATIBLE requested) and
DEFAULT (MKL_CBWR unset). Their words stay exactly as recorded. The MKL export
inventory (run 46253901459) shows that MATLAB R2026b's MKL reported
"CNR branch auto" in 212 of 212 version strings. So the effective conditional
numerical reproducibility mode in those runs was AUTO (MKL_CBWR_AUTO = 2), whatever
the label, and the label names the request, not the effective mode. Read every
earlier COMPATIBLE or DEFAULT result with that note. The effective-MKL gate
(step b) records and requires the effective mode itself, in-process.
