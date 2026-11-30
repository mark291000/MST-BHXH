import { nfc, stripAccents } from "./util.js";

const OLD_PROVINCES = [
  ["01", "Thành phố Hà Nội"], ["02", "Tỉnh Hà Giang"], ["04", "Tỉnh Cao Bằng"],
  ["06", "Tỉnh Bắc Kạn"], ["08", "Tỉnh Tuyên Quang"], ["10", "Tỉnh Lào Cai"],
  ["11", "Tỉnh Điện Biên"], ["12", "Tỉnh Lai Châu"], ["14", "Tỉnh Sơn La"],
  ["15", "Tỉnh Yên Bái"], ["17", "Tỉnh Hòa Bình"], ["19", "Tỉnh Thái Nguyên"],
  ["20", "Tỉnh Lạng Sơn"], ["22", "Tỉnh Quảng Ninh"], ["24", "Tỉnh Bắc Giang"],
  ["25", "Tỉnh Phú Thọ"], ["26", "Tỉnh Vĩnh Phúc"], ["27", "Tỉnh Bắc Ninh"],
  ["30", "Tỉnh Hải Dương"], ["31", "Thành phố Hải Phòng"], ["33", "Tỉnh Hưng Yên"],
  ["34", "Tỉnh Thái Bình"], ["35", "Tỉnh Hà Nam"], ["36", "Tỉnh Nam Định"],
  ["37", "Tỉnh Ninh Bình"], ["38", "Tỉnh Thanh Hóa"], ["40", "Tỉnh Nghệ An"],
  ["42", "Tỉnh Hà Tĩnh"], ["44", "Tỉnh Quảng Bình"], ["45", "Tỉnh Quảng Trị"],
  ["46", "Thành phố Huế"], ["48", "Thành phố Đà Nẵng"], ["49", "Tỉnh Quảng Nam"],
  ["51", "Tỉnh Quảng Ngãi"], ["52", "Tỉnh Bình Định"], ["54", "Tỉnh Phú Yên"],
  ["56", "Tỉnh Khánh Hòa"], ["58", "Tỉnh Ninh Thuận"], ["60", "Tỉnh Bình Thuận"],
  ["62", "Tỉnh Kon Tum"], ["64", "Tỉnh Gia Lai"], ["66", "Tỉnh Đắk Lắk"],
  ["67", "Tỉnh Đắk Nông"], ["68", "Tỉnh Lâm Đồng"], ["70", "Tỉnh Bình Phước"],
  ["72", "Tỉnh Tây Ninh"], ["74", "Tỉnh Bình Dương"], ["75", "Tỉnh Đồng Nai"],
  ["77", "Tỉnh Bà Rịa - Vũng Tàu"], ["79", "Thành phố Hồ Chí Minh"],
  ["80", "Tỉnh Long An"], ["82", "Tỉnh Tiền Giang"], ["83", "Tỉnh Bến Tre"],
  ["84", "Tỉnh Trà Vinh"], ["86", "Tỉnh Vĩnh Long"], ["87", "Tỉnh Đồng Tháp"],
  ["89", "Tỉnh An Giang"], ["91", "Tỉnh Kiên Giang"], ["92", "Thành phố Cần Thơ"],
  ["93", "Tỉnh Hậu Giang"], ["94", "Tỉnh Sóc Trăng"], ["95", "Tỉnh Bạc Liêu"],
  ["96", "Tỉnh Cà Mau"],
];
const OLD_MAP = new Map(OLD_PROVINCES);

const WEB_PROVINCES = [
  "Tỉnh An Giang", "Tỉnh Lạng Sơn", "Thành phố Cần Thơ", "Tỉnh Kon Tum", "Tỉnh Ninh Thuận",
  "Tỉnh Bình Dương", "Tỉnh Bạc Liêu", "Tỉnh Thái Bình", "Tỉnh Quảng Trị", "Tỉnh Tuyên Quang",
  "Tỉnh Sơn La", "Thành phố Hải Phòng", "Tỉnh Ninh Bình", "Thành phố Huế", "Tỉnh Gia Lai",
  "Tỉnh Đồng Tháp", "Tỉnh Nam Định", "Tỉnh Bến Tre", "Tỉnh Phú Yên", "Tỉnh Hậu Giang",
  "Tỉnh Hòa Bình", "Tỉnh Lào Cai", "Tỉnh Thái Nguyên", "Tỉnh Phú Thọ", "Tỉnh Hà Tĩnh",
  "Tỉnh Đắk Lắk", "Tỉnh Sóc Trăng", "Tỉnh Vĩnh Phúc", "Tỉnh Bình Thuận",
  "Tỉnh Bà Rịa - Vũng Tàu", "Tỉnh Hà Giang", "Tỉnh Quảng Ngãi", "Thành phố Hồ Chí Minh",
  "Tỉnh Tây Ninh", "Tỉnh Hà Nam", "Tỉnh Bình Phước", "Tỉnh Quảng Nam", "Tỉnh Trà Vinh",
  "Tỉnh Điện Biên", "Tỉnh Thanh Hóa", "Thành phố Đà Nẵng", "Tỉnh Lâm Đồng", "Tỉnh Bắc Ninh",
  "Tỉnh Hải Dương", "Tỉnh Đắk Nông", "Tỉnh Hưng Yên", "Tỉnh Cà Mau", "Tỉnh Cao Bằng",
  "Tỉnh Lai Châu", "Thành phố Quảng Ninh", "Tỉnh Nghệ An", "Tỉnh Khánh Hòa",
  "Thành phố Đồng Nai", "Tỉnh Vĩnh Long", "Tỉnh Bắc Kạn", "Thành phố Hà Nội",
  "Thành phố Bắc Ninh",
];

const MERGE_GROUPS = [
  ["Tuyên Quang", "Hà Giang"], ["Lào Cai", "Yên Bái"], ["Thái Nguyên", "Bắc Kạn"],
  ["Phú Thọ", "Vĩnh Phúc", "Hòa Bình"], ["Bắc Ninh", "Bắc Giang"],
  ["Hưng Yên", "Thái Bình"], ["Hải Phòng", "Hải Dương"],
  ["Ninh Bình", "Hà Nam", "Nam Định"], ["Quảng Trị", "Quảng Bình"],
  ["Đà Nẵng", "Quảng Nam"], ["Quảng Ngãi", "Kon Tum"], ["Gia Lai", "Bình Định"],
  ["Khánh Hòa", "Ninh Thuận"], ["Lâm Đồng", "Đắk Nông", "Bình Thuận"],
  ["Đắk Lắk", "Phú Yên"], ["Hồ Chí Minh", "Bình Dương", "Bà Rịa - Vũng Tàu"],
  ["Đồng Nai", "Bình Phước"], ["Tây Ninh", "Long An"],
  ["Cần Thơ", "Sóc Trăng", "Hậu Giang"], ["Vĩnh Long", "Bến Tre", "Trà Vinh"],
  ["Đồng Tháp", "Tiền Giang"], ["Cà Mau", "Bạc Liêu"], ["An Giang", "Kiên Giang"],
];

const PROV_ALIASES = {
  hcm: "hochiminh", tphcm: "hochiminh", saigon: "hochiminh", sg: "hochiminh",
  thuathienhue: "hue", brvt: "bariavungtau", vungtau: "bariavungtau",
  daclac: "daklak", daclak: "daklak", daklac: "daklak", dacnong: "daknong",
  baccan: "backan", hn: "hanoi", hp: "haiphong", dn: "danang",
};

const AUTO_NEARBY = {
  "01": ["Bắc Ninh", "Hưng Yên", "Vĩnh Phúc", "Hà Nam"],
  "02": ["Tuyên Quang", "Lào Cai", "Thái Nguyên", "Bắc Ninh"],
  "04": ["Lạng Sơn", "Thái Nguyên", "Bắc Ninh", "Hà Nội"],
  "06": ["Thái Nguyên", "Cao Bằng", "Bắc Ninh", "Hà Nội"],
  "08": ["Thái Nguyên", "Phú Thọ", "Vĩnh Phúc", "Hà Nội"],
  "10": ["Yên Bái", "Phú Thọ", "Vĩnh Phúc", "Hà Nội"],
  "11": ["Sơn La", "Lai Châu", "Hà Nội", "Bắc Ninh"],
  "12": ["Lào Cai", "Điện Biên", "Sơn La", "Hà Nội"],
  "14": ["Hòa Bình", "Điện Biên", "Hà Nội", "Bắc Ninh"],
  "15": ["Lào Cai", "Phú Thọ", "Vĩnh Phúc", "Hà Nội"],
  "17": ["Hà Nội", "Phú Thọ", "Sơn La", "Bắc Ninh"],
  "19": ["Bắc Ninh", "Bắc Giang", "Hà Nội", "Vĩnh Phúc"],
  "20": ["Bắc Giang", "Bắc Ninh", "Thái Nguyên", "Hà Nội"],
  "22": ["Hải Phòng", "Hải Dương", "Bắc Giang", "Bắc Ninh"],
  "24": ["Bắc Ninh", "Thái Nguyên", "Hà Nội", "Hải Dương"],
  "25": ["Vĩnh Phúc", "Hà Nội", "Tuyên Quang", "Bắc Ninh"],
  "26": ["Hà Nội", "Phú Thọ", "Bắc Ninh", "Thái Nguyên"],
  "27": ["Bắc Giang", "Hà Nội", "Hưng Yên", "Hải Dương"],
  "30": ["Hải Phòng", "Bắc Ninh", "Hưng Yên", "Hà Nội"],
  "31": ["Hải Dương", "Quảng Ninh", "Thái Bình", "Bắc Ninh"],
  "33": ["Hà Nội", "Hải Dương", "Bắc Ninh", "Thái Bình"],
  "34": ["Hải Phòng", "Nam Định", "Hưng Yên", "Hà Nội"],
  "35": ["Hà Nội", "Nam Định", "Ninh Bình", "Bắc Ninh"],
  "36": ["Hà Nam", "Ninh Bình", "Thái Bình", "Hà Nội"],
  "37": ["Nam Định", "Hà Nam", "Thanh Hóa", "Hà Nội"],
  "38": ["Ninh Bình", "Nghệ An", "Hà Nội", "Bắc Ninh"],
  "40": ["Hà Tĩnh", "Thanh Hóa", "Hà Nội", "Bình Dương"],
  "42": ["Nghệ An", "Quảng Bình", "Hà Nội", "Bình Dương"],
  "44": ["Quảng Trị", "Hà Tĩnh", "Huế", "Bình Dương"],
  "45": ["Quảng Bình", "Huế", "Đà Nẵng", "Bình Dương"],
  "46": ["Quảng Trị", "Đà Nẵng", "Quảng Nam", "Bình Dương"],
  "48": ["Quảng Nam", "Huế", "Quảng Ngãi", "Hồ Chí Minh"],
  "49": ["Đà Nẵng", "Quảng Ngãi", "Bình Dương", "Hồ Chí Minh"],
  "51": ["Quảng Nam", "Đà Nẵng", "Bình Định", "Bình Dương"],
  "52": ["Quảng Ngãi", "Gia Lai", "Bình Dương", "Hồ Chí Minh"],
  "54": ["Khánh Hòa", "Bình Định", "Đắk Lắk", "Bình Dương"],
  "56": ["Phú Yên", "Ninh Thuận", "Hồ Chí Minh", "Bình Dương"],
  "58": ["Khánh Hòa", "Bình Thuận", "Hồ Chí Minh", "Bình Dương"],
  "60": ["Đồng Nai", "Hồ Chí Minh", "Bình Dương", "Lâm Đồng"],
  "62": ["Gia Lai", "Quảng Ngãi", "Bình Dương", "Hồ Chí Minh"],
  "64": ["Kon Tum", "Đắk Lắk", "Bình Dương", "Hồ Chí Minh"],
  "66": ["Đắk Nông", "Gia Lai", "Bình Dương", "Hồ Chí Minh"],
  "67": ["Đắk Lắk", "Bình Phước", "Bình Dương", "Hồ Chí Minh"],
  "68": ["Đồng Nai", "Bình Dương", "Hồ Chí Minh", "Bình Thuận"],
  "70": ["Bình Dương", "Đồng Nai", "Hồ Chí Minh", "Tây Ninh"],
  "72": ["Bình Dương", "Hồ Chí Minh", "Long An", "Bình Phước"],
  "74": ["Hồ Chí Minh", "Đồng Nai", "Bình Phước", "Tây Ninh"],
  "75": ["Bình Dương", "Hồ Chí Minh", "Bà Rịa - Vũng Tàu", "Bình Phước"],
  "77": ["Đồng Nai", "Hồ Chí Minh", "Bình Dương", "Bình Thuận"],
  "79": ["Bình Dương", "Đồng Nai", "Long An", "Bà Rịa - Vũng Tàu"],
  "80": ["Hồ Chí Minh", "Bình Dương", "Tiền Giang", "Tây Ninh"],
  "82": ["Long An", "Hồ Chí Minh", "Bến Tre", "Bình Dương"],
  "83": ["Tiền Giang", "Vĩnh Long", "Hồ Chí Minh", "Bình Dương"],
  "84": ["Vĩnh Long", "Bến Tre", "Hồ Chí Minh", "Bình Dương"],
  "86": ["Cần Thơ", "Đồng Tháp", "Hồ Chí Minh", "Bình Dương"],
  "87": ["An Giang", "Tiền Giang", "Hồ Chí Minh", "Bình Dương"],
  "89": ["Cần Thơ", "Kiên Giang", "Hồ Chí Minh", "Bình Dương"],
  "91": ["An Giang", "Cần Thơ", "Hồ Chí Minh", "Bình Dương"],
  "92": ["Hậu Giang", "Vĩnh Long", "Hồ Chí Minh", "Bình Dương"],
  "93": ["Cần Thơ", "Sóc Trăng", "Hồ Chí Minh", "Bình Dương"],
  "94": ["Cần Thơ", "Bạc Liêu", "Hồ Chí Minh", "Bình Dương"],
  "95": ["Cà Mau", "Sóc Trăng", "Hồ Chí Minh", "Bình Dương"],
  "96": ["Bạc Liêu", "Kiên Giang", "Hồ Chí Minh", "Bình Dương"],
};

export function provKey(name) {
  let s = stripAccents(name).toLowerCase().replace(/[^a-z0-9]/g, "");
  for (const p of ["thanhpho", "tinh", "tp"]) {
    if (s.startsWith(p) && s.length > p.length + 1) { s = s.slice(p.length); break; }
  }
  return PROV_ALIASES[s] ?? s;
}

const CANON = {};
for (const [, v] of OLD_PROVINCES) CANON[provKey(v)] = v;
const webCnt = {};
for (const v of WEB_PROVINCES) webCnt[provKey(v)] = (webCnt[provKey(v)] || 0) + 1;
for (const v of WEB_PROVINCES) {
  const k = provKey(v);
  if (webCnt[k] === 1 || !(k in CANON)) CANON[k] = v;
}
const KNOWN_PROV = Object.keys(CANON);
const KNOWN_SET = new Set(KNOWN_PROV);
const NEW_OF = {};
for (const g of MERGE_GROUPS) for (const x of g) NEW_OF[provKey(x)] = provKey(g[0]);
const NEW_NAME = {};
for (const [k, v] of Object.entries(CANON)) if ((NEW_OF[k] ?? k) === k) NEW_NAME[k] = v;

function longestMatch(a, b, alo, ahi, blo, bhi) {
  let bi = alo, bj = blo, bs = 0;
  let prev = new Map();
  for (let i = alo; i < ahi; i++) {
    const cur = new Map();
    for (let j = blo; j < bhi; j++) {
      if (a[i] !== b[j]) continue;
      const k = (prev.get(j - 1) || 0) + 1;
      cur.set(j, k);
      if (k > bs) { bi = i - k + 1; bj = j - k + 1; bs = k; }
    }
    prev = cur;
  }
  return [bi, bj, bs];
}

function ratio(a, b) {
  let matches = 0;
  const stack = [[0, a.length, 0, b.length]];
  while (stack.length) {
    const [alo, ahi, blo, bhi] = stack.pop();
    const [i, j, k] = longestMatch(a, b, alo, ahi, blo, bhi);
    if (k) {
      matches += k;
      if (alo < i && blo < j) stack.push([alo, i, blo, j]);
      if (i + k < ahi && j + k < bhi) stack.push([i + k, ahi, j + k, bhi]);
    }
  }
  const t = a.length + b.length;
  return t ? (2 * matches) / t : 1;
}

export function resolveProvince(tinh) {
  const k = provKey(tinh);
  if (!k) return null;
  if (KNOWN_SET.has(k)) return k;
  let best = null, bestScore = -1;
  for (const x of KNOWN_PROV) {
    const s = ratio(x, k);
    if (s >= 0.85 && (s > bestScore || (s === bestScore && x > best))) { best = x; bestScore = s; }
  }
  return best;
}

export function canonProvince(tinh) {
  const k = resolveProvince(tinh);
  return k ? CANON[k] : null;
}

export function toNewProvince(tinh) {
  const k = resolveProvince(tinh);
  if (k === null) return null;
  return NEW_OF[k] ?? k;
}

export function cccdProvinceCode(cccd) {
  const d = String(cccd ?? "").replace(/\D/g, "");
  if (d.length === 12 && d[0] === "0" && OLD_MAP.has(d.slice(1, 3))) return d.slice(1, 3);
  return null;
}

function hubsFor(pc) {
  const n = pc ? parseInt(pc, 10) : 74;
  if (n <= 37) return ["Hà Nội", "Bắc Ninh", "Hải Phòng", "Hưng Yên", "Thái Nguyên"];
  if (n <= 58 || [62, 64, 66].includes(n)) return ["Đà Nẵng", "Hồ Chí Minh", "Đồng Nai"];
  return ["Hồ Chí Minh", "Đồng Nai", "Tây Ninh", "Cần Thơ", "Lâm Đồng"];
}

function region(n) {
  if (n <= 37) return 0;
  if (n <= 58) return 1;
  if (n <= 68) return 2;
  return 3;
}

const REGION_ORDER = { 0: [0, 1, 2, 3], 1: [1, 2, 3, 0], 2: [2, 1, 3, 0], 3: [3, 2, 1, 0] };

export const NEW_CODE = {};
for (const [c, n] of OLD_PROVINCES) {
  const k = provKey(n);
  if ((NEW_OF[k] ?? k) === k) NEW_CODE[k] = parseInt(c, 10);
}
const ALL_NEW = Object.keys(NEW_CODE).sort((a, b) => NEW_CODE[a] - NEW_CODE[b]);

export function newProvName(nk) {
  return NEW_NAME[nk] || CANON[nk] || nk;
}

export function autoProvincePlan(cccd) {
  const pc = cccdProvinceCode(cccd);
  let names = pc ? [OLD_MAP.get(pc), ...(AUTO_NEARBY[pc] || [])] : [];
  names = names.concat(hubsFor(pc));
  const plan = [];
  for (const nm of names) {
    const k = resolveProvince(nm);
    if (k === null) continue;
    const nk = NEW_OF[k] ?? k;
    if (nk in NEW_CODE && !plan.includes(nk)) plan.push(nk);
  }
  const base = pc ? parseInt(pc, 10) : 74;
  const order = REGION_ORDER[region(base)];
  const rest = ALL_NEW.filter((k) => !plan.includes(k));
  rest.sort((a, b) => {
    const ra = order.indexOf(region(NEW_CODE[a])), rb = order.indexOf(region(NEW_CODE[b]));
    if (ra !== rb) return ra - rb;
    return Math.abs(NEW_CODE[a] - base) - Math.abs(NEW_CODE[b] - base);
  });
  return plan.concat(rest);
}

function provWords(name) {
  let s = stripAccents(nfc(name)).toLowerCase();
  s = s.replace(/^\s*(tinh|thanh pho|tp\.?)\s+/, "");
  return s.split(/[^a-z0-9]+/).filter(Boolean);
}

const searchKey = (s) => stripAccents(nfc(s)).toLowerCase().replace(/[^a-z0-9]/g, "");

const PROV_SEARCH = {};
for (const nk of ALL_NEW) {
  const names = [newProvName(nk)];
  for (const [, v] of OLD_PROVINCES) {
    const k = provKey(v);
    if ((NEW_OF[k] ?? k) === nk && !names.includes(v)) names.push(v);
  }
  const ent = names.map((nm) => {
    const w = provWords(nm);
    return [w.join(""), w.map((x) => x[0]).join(""), nm];
  });
  for (const [a, t] of Object.entries(PROV_ALIASES)) {
    if ((NEW_OF[t] ?? t) === nk) ent.push([a, a, names[0]]);
  }
  PROV_SEARCH[nk] = ent;
}

export function provSearch(nk, q) {
  q = searchKey(q);
  if (!q) return [true, ""];
  const main = newProvName(nk);
  for (const [full, init, nm] of PROV_SEARCH[nk] || []) {
    if (full.includes(q) || init.startsWith(q) || full.startsWith(q)) return [true, nm === main ? "" : nm];
  }
  return [false, ""];
}
