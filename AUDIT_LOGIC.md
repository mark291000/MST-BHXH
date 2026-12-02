# MST & BHXH Streamlit migration audit

## Reference
- Desktop reference: `tra_cuu_v22_V1.0(1).py`
- Streamlit app: `app.py`

## Findings before revision
1. The core MST/BHXH parsing, CAPTCHA/OCR, SSL compatibility, province resolution/merger mapping, date parsing, access-control checks, request throttling and Scheduler implementation were copied from the desktop source.
2. The Streamlit screen did **not** use the copied `Scheduler` or `run_worker`; it ran each row sequentially. This removed the desktop's up-to-3-worker execution and the special automatic-province scheduling behavior.
3. The Streamlit screen did not implement desktop controls such as pause/resume, pause-one-row, retry-one-row, duplicate-row result sharing, interactive filter popups, or the Excel-like grid's keyboard/clipboard behaviors.
4. The Streamlit screen did not call `check_app_version()`, although the version-check functions were present.
5. The Streamlit version string was `V1.0-Streamlit`, so it did not match the desktop version key `V1.0` in the shared App version sheet.
6. The output table was a separate read-only results view, not the same editable/locked-column grid used by the desktop app. Exact pixel/interaction parity is not possible between Tkinter and a browser-based Streamlit app.

## Changes in this revision
- Restored `APP_VERSION = "V1.0"` so the same App version row is checked.
- Added the desktop's fail-open version check behavior. Mandatory expired versions stop the app; optional updates show a notice and update link.
- Reworked the lookup execution to use the existing `Scheduler` and `run_worker`, restoring concurrent workers and automatic BHXH province-plan scheduling rather than running one row at a time.
- Preserved input row order after concurrent execution.
- Added input templates, a clearer card-based layout, and retry behavior: unchanged successful/no-result rows are retained; failed/captcha rows and new/edited rows are retried. The explicit "Tra cứu lại toàn bộ" action forces all valid rows to run again.
- Kept usage reporting opt-in through Streamlit Secrets; no usage key is embedded in the repository.
- Retained Excel export and the existing original output fields.

## Remaining platform differences / limitations
- Streamlit cannot reproduce Tkinter's native ExcelGrid pixel-for-pixel or its full keyboard, clipboard, filter-popup, per-row pause/resume, animated retry controls, and live editable result cells without a substantial custom frontend component.
- This web revision uses the shared 3-worker Scheduler, but does not expose live pause/stop/per-row pause controls while a Streamlit run is executing. The current run completes or exits on a request/rate-limit error.
- CAPTCHA/OCR and source websites must be tested against live government websites after deployment. A static code check cannot guarantee external website availability or CAPTCHA recognition success.
- Streamlit Community Cloud Google OAuth requires valid Web application OAuth credentials and exact redirect URI configured in Streamlit Secrets. Do not commit `secrets.toml`.

## Validation performed
- Python syntax/AST parse passed for the revised `app.py`.
- Pure helper-function checks are included in the delivery notes; no live MST/BHXH requests or Google OAuth login were executed in this offline environment.

## Additional offline checks on the revised package
- `ast.parse(app.py)`: passed.
- Import check with a minimal Streamlit stub: passed. (The Streamlit package itself is not installed in the offline validation environment.)
- MST/BHXH input normalization and validation, province alias normalization, and date parsing: passed.
- XLSX export: generated and reopened with OpenPyXL; expected worksheet and headers verified.
- Shared worker-pool simulation: 3 rows produced 3 result events and all 3 workers exited.
- Automatic BHXH province scheduler simulation: moved through the ordered province plan and returned a successful result.
- Compared shared top-level logic definitions against the desktop source: all matching definitions were identical except `check_access`, whose signature intentionally accepts the verified Google email instead of reading a Windows account.
