const USAGE_KEY = "DOI_THANH_KHOA_MOI";
const USER_SHEET = "User";
const COL_LAST = "lần sử dụng cuối";
const COL_TOTAL = "tổng lượt tra cứu";

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function norm_(s) {
  return String(s || "").normalize("NFC").replace(/\s+/g, " ").trim().toLowerCase();
}

function doGet() {
  return json_({ ok: true, service: "usage" });
}

function doPost(e) {
  let data = {};
  try { data = JSON.parse(e.postData.contents || "{}"); } catch (err) { return json_({ ok: false, error: "bad_json" }); }
  if (data.key !== USAGE_KEY) return json_({ ok: false, error: "bad_key" });
  const email = norm_(data.email);
  const count = Math.max(0, Math.min(5000, parseInt(data.count, 10) || 0));
  if (!email) return json_({ ok: false, error: "no_email" });

  const lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    const sh = SpreadsheetApp.getActive().getSheetByName(USER_SHEET);
    const values = sh.getDataRange().getValues();
    const head = values[0].map(norm_);
    const iAcc = head.findIndex((h) => h.includes("tài khoản") || h.includes("mail"));
    const iLast = head.indexOf(COL_LAST);
    const iTotal = head.indexOf(COL_TOTAL);
    if (iAcc < 0 || iLast < 0 || iTotal < 0) return json_({ ok: false, error: "missing_columns" });
    for (let r = 1; r < values.length; r++) {
      if (norm_(values[r][iAcc]) !== email) continue;
      const now = Utilities.formatDate(new Date(), "Asia/Ho_Chi_Minh", "dd/MM/yyyy HH:mm");
      sh.getRange(r + 1, iLast + 1).setNumberFormat("@").setValue(now);
      const cur = parseInt(values[r][iTotal], 10) || 0;
      sh.getRange(r + 1, iTotal + 1).setValue(cur + count);
      return json_({ ok: true });
    }
    return json_({ ok: false, error: "not_found" });
  } finally {
    lock.releaseLock();
  }
}
