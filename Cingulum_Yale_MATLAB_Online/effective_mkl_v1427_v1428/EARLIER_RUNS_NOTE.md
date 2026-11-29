# Note on earlier COMPATIBLE and DEFAULT runs (29 Nov 2026)

Owner ruling of 29 Nov 2026. This note changes no frozen file, forecast,
prediction or freeze, and no earlier receipt or label is rewritten.

Earlier runs used the labels COMPATIBLE (MKL_CBWR=COMPATIBLE requested) and
DEFAULT (MKL_CBWR unset). Their words stay exactly as recorded. In the 212 earlier
lane runs that logged MATLAB's MKL version string, and in gate A run 46219940834's
MKL_VERBOSE output, MKL reported "CNR branch auto" / "CNR:AUTO". The MKL export
inventory (run 46253901459) ran no MATLAB and only measured exports, so it is not
the source of that statement. That report is MKL's own statement of its mode, not
a measurement made by this lane: it may be only a label, and the label names the
request, not necessarily the effective mode. Read every earlier COMPATIBLE or
DEFAULT result with that in mind. The effective-MKL gate (step b) reads the
effective conditional numerical reproducibility mode directly, in-process, with
MKL_CBWR_Get after MATLAB has loaded its MKL; that read is the direct measurement.
