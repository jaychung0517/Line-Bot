/**
 * 台股 K 線訓練｜私人圖庫同步｜首批 16 案例
 *
 * 以使用者自己的 Google Apps Script 授權讀取 Google Drive，不需要
 * Streamlit 的七天 OAuth Refresh Token；只上傳 SHA 核對過的 32 張 PNG。
 * 結果索引與複盤圖留在 Supabase Private Storage，絕不公開。
 *
 * Properties (Script Settings → Script Properties):
 *   SOURCE_FOLDER_ID: Google Drive 私人圖庫資料夾 ID
 *   SUPABASE_URL: https://<your-project-ref>.supabase.co
 *   SUPABASE_SECRET_KEY: sb_secret_... (legacy service_role JWT 亦可)
 * Do NOT put credentials in this file or your GitHub repository.
 */
const CFG = Object.freeze({
  bucket: "kline-gallery-private",
  pack: "pilot16-20261116",
  filename: "TW_V13_SideStudy_32_Charts_8Success_8Failure_E0_E3_20261116.zip",
  schema: "V13_32_CHARTS_E0_E3_8MODES_8SUCC_8FAIL",
  catalogFormat: "KLINE_PRIVATE_CATALOG_V1",
  packFormat: "KLINE_PRIVATE_PACK_V1",
  maxZipBytes: 30000000,
  maxActiveImageBytes: 800000000,
  maxUploadPerExecution: 8,
  cursorKey: "KLINE_PILOT16_CURSOR",
  holdout: ["CH_0003", "CH_0005", "CH_0012", "CH_0013"],
});

function digest_(bytes) {
  return Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, bytes)
    .map(b => ("0" + (b & 255).toString(16)).slice(-2)).join("");
}

function props_() {
  const props = PropertiesService.getScriptProperties();
  const folder = String(props.getProperty("SOURCE_FOLDER_ID") || "");
  const endpoint = String(props.getProperty("SUPABASE_URL") || "").replace(/\/$/, "");
  const key = String(props.getProperty("SUPABASE_SECRET_KEY") || "");
  if (!/^[a-zA-Z0-9_-]{10,}$/.test(folder)) throw Error("SOURCE_FOLDER_ID 不正確");
  if (!/^https:\/\/[a-z0-9-]+\.supabase\.co$/.test(endpoint)) throw Error("SUPABASE_URL 必須是官方 https 網址");
  if (!(/^(sb_secret_|eyJ)/.test(key))) throw Error("必須使用 Supabase 私密後端 Key，不可使用 anon/publishable");
  return { props, folder, endpoint, key };
}

function headers_(key) {
  const h = {"apikey": key};
  // Supabase opaque sb_secret_ keys belong on apikey only, NOT Bearer.
  if (key.startsWith("eyJ")) h["Authorization"] = "Bearer " + key;
  return h;
}

function objectUrl_(ctx, path) {
  if (!/^[A-Za-z0-9_./-]+$/.test(path) || path.includes("..")) {
    throw Error("不合法的 Supabase 物件路徑");
  }
  return ctx.endpoint + "/storage/v1/object/authenticated/" + CFG.bucket + "/" +
    path.split("/").map(encodeURIComponent).join("/");
}

function uploadUrl_(ctx, path) {
  if (!/^[A-Za-z0-9_./-]+$/.test(path) || path.includes("..")) {
    throw Error("不合法的 Supabase 上傳路徑");
  }
  return ctx.endpoint + "/storage/v1/object/" + CFG.bucket + "/" +
    path.split("/").map(encodeURIComponent).join("/");
}

function fetchPrivate_(ctx, path, allowMissing) {
  const res = UrlFetchApp.fetch(objectUrl_(ctx, path), {
    method: "get", headers: headers_(ctx.key), muteHttpExceptions: true,
    followRedirects: false,
  });
  const status = res.getResponseCode();
  if (allowMissing && status === 404) return null;
  if (status !== 200) throw Error("Supabase 私有讀取失敗 HTTP " + status);
  return res.getBlob().getBytes();
}

function putPrivate_(ctx, path, bytes, mime, expected, upsert) {
  const headers = headers_(ctx.key);
  if (upsert) headers["x-upsert"] = "true";
  const res = UrlFetchApp.fetch(uploadUrl_(ctx, path), {
    method: "post", contentType: mime, headers,
    payload: bytes, muteHttpExceptions: true, followRedirects: false,
  });
  const status = res.getResponseCode();
  if (status >= 200 && status < 300) return;
  if (status === 409 && !upsert) {
    const existing = fetchPrivate_(ctx, path, false);
    if (digest_(existing) === expected) return; // idempotent, verified
    throw Error("Storage 已存在不同內容：" + path);
  }
  throw Error("Supabase 圖庫上傳失敗 HTTP " + status + " (" + path + ")");
}

function readPilot_(folderId) {
  const files = DriveApp.getFolderById(folderId).getFilesByName(CFG.filename);
  if (!files.hasNext()) throw Error("Google Drive 找不到首批 16 題 ZIP");
  const file = files.next();
  if (files.hasNext()) throw Error("Drive 出現多個同名圖庫，拒絕混用");
  if (file.getSize() > CFG.maxZipBytes) throw Error("圖庫 ZIP 超過 30 MB");
  const blobs = Utilities.unzip(file.getBlob());
  const map = {};
  blobs.forEach(b => {
    const name = b.getName();
    if (Object.prototype.hasOwnProperty.call(map, name)) throw Error("ZIP 重複檔案：" + name);
    map[name] = b;
  });
  const manifestBlob = map["qa/final_manifest_SHA256.json"];
  const indexBlob = map["qa/chart_index_PRIVATE_spoiler.csv"];
  if (!manifestBlob || !indexBlob) throw Error("圖庫缺少 QA 來源索引");
  const sourceManifestBytes = manifestBlob.getBytes();
  const sourceManifest = JSON.parse(manifestBlob.getDataAsString("UTF-8"));
  if (sourceManifest.schema !== CFG.schema) throw Error("來源研究 schema 不符合 16 題 QA");
  if (digest_(indexBlob.getBytes()) !== sourceManifest.files["qa/chart_index_PRIVATE_spoiler.csv"]) {
    throw Error("原始結果索引 SHA256 不符");
  }
  const csvText = indexBlob.getDataAsString("UTF-8").replace(/^\uFEFF/, "");
  const parsed = Utilities.parseCsv(csvText);
  const columns = parsed.shift();
  const rows = parsed.filter(r => r.length && r[0]).map(r =>
    Object.fromEntries(columns.map((name, i) => [name, r[i] || ""])));
  if (rows.length !== 16) throw Error("只有完整 16 案例才允許發布");
  const unique = {}, cases = [], uploadImages = [];
  let successCount = 0, imageBytes = 0;
  rows.forEach(row => {
    const cid = row.chart_id;
    if (!/^CH_[0-9]{4}$/.test(cid) || unique[cid]) throw Error("匿名案例 ID 無效或重複");
    unique[cid] = true;
    if (!/^[0-9]{4,6}$/.test(row.code) || !/^\d{4}-\d{2}-\d{2}$/.test(row.T)) {
      throw Error("股票或事件日期格式不符");
    }
    let category;
    if (row.market_group === "SUCCESS_8MODE_GE2R") {
      category = "success"; successCount++;
    } else if (row.market_group === "FAILURE_8MODE_LT0R") {
      category = "failure";
    } else throw Error("非正式 QA 標籤不可自動混入題庫");

    const metadata = {
      chart_id: cid,
      code: row.code,
      T: row.T,
      market_group: row.market_group,
      case_class: category,
      split: CFG.holdout.includes(cid) ? "VALIDATION" : "TRAIN",
      median_net_R_8mode: row.median_net_R_8mode,
      research_status: row.research_status,
    };
    ["blind", "reveal"].forEach(view => {
      const sourcePath = row[view + "_image"];
      const expectedSha = row[view + "_sha256"];
      if (!sourcePath.startsWith(view + "/") || !/^blind\/CH_[0-9]{4}_[a-z0-9_]+\.png$|^reveal\/CH_[0-9]{4}_[a-z0-9_]+\.png$/.test(sourcePath)) {
        throw Error("圖庫圖片路徑不合法");
      }
      const blob = map[sourcePath];
      if (!blob) throw Error("找不到圖片：" + sourcePath);
      const bytes = blob.getBytes();
      const actual = digest_(bytes);
      if (actual !== expectedSha || actual !== sourceManifest.files[sourcePath]) {
        throw Error("圖片來源 SHA256 不一致：" + cid + " / " + view);
      }
      if (bytes.length > 3000000) throw Error("單張 PNG 過大");
      const targetPath = "packs/" + CFG.pack + "/" + sourcePath;
      metadata[view + "_image"] = targetPath;
      metadata[view + "_sha256"] = expectedSha;
      uploadImages.push({path: targetPath, bytes, sha256: expectedSha});
      imageBytes += bytes.length;
    });
    cases.push(metadata);
  });
  if (successCount !== 8 || CFG.holdout.some(cid => !unique[cid])) {
    throw Error("成功/驗收案例數量不符原先研究驗收");
  }
  return {
    pack: {
      format: CFG.packFormat,
      batch_id: CFG.pack,
      source_schema: CFG.schema,
      source_manifest_sha256: digest_(sourceManifestBytes),
      cases,
    },
    uploadImages, imageBytes,
  };
}

/**
 * Manual run initially; optionally install a 15-minute temporary trigger.
 * At most 8 images per run; manifest & catalog are published only at the end.
 */
function syncPilot16() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(10000)) throw Error("另一次圖庫同步尚在執行");
  try {
    const ctx = props_();
    const catalogBytes = fetchPrivate_(ctx, "catalog.json", true);
    const catalog = catalogBytes ?
      JSON.parse(Utilities.newBlob(catalogBytes).getDataAsString("UTF-8")) :
      {format: CFG.catalogFormat, packs: []};
    if (catalog.format !== CFG.catalogFormat || !Array.isArray(catalog.packs)) {
      throw Error("既有 catalog 格式不正確，禁止覆蓋");
    }
    if (catalog.packs.some(p => p.batch_id === CFG.pack)) {
      console.log("16 題已完整發布；不重新上傳或更改現有資料");
      stopPilotTrigger_();
      return;
    }
    const source = readPilot_(ctx.folder);
    const priorBytes = catalog.packs.reduce((sum, p) => sum + Number(p.image_bytes || 0), 0);
    if (priorBytes + source.imageBytes > CFG.maxActiveImageBytes) {
      throw Error("容量預算超過 800 MB，請先檢查保留批次，禁止自動刪檔");
    }
    const next = Math.min(Number(ctx.props.getProperty(CFG.cursorKey) || 0),
                          source.uploadImages.length);
    const until = Math.min(next + CFG.maxUploadPerExecution, source.uploadImages.length);
    for (let i = next; i < until; i++) {
      const entry = source.uploadImages[i];
      putPrivate_(ctx, entry.path, entry.bytes, "image/png", entry.sha256, false);
      ctx.props.setProperty(CFG.cursorKey, String(i + 1));
    }
    console.log("圖庫圖片上傳進度 " + until + " / " + source.uploadImages.length);
    if (until < source.uploadImages.length) return;

    // Publish the private manifest LAST so incomplete packs are never visible.
    const packBytes = Utilities.newBlob(JSON.stringify(source.pack)).getBytes();
    const packSha = digest_(packBytes);
    putPrivate_(ctx, "packs/" + CFG.pack + "/manifest.json",
                packBytes, "application/json", packSha, false);
    catalog.packs.push({
      batch_id: CFG.pack,
      manifest_sha256: packSha,
      case_count: source.pack.cases.length,
      image_bytes: source.imageBytes,
    });
    const catalogBytesNew = Utilities.newBlob(JSON.stringify(catalog)).getBytes();
    putPrivate_(ctx, "catalog.json", catalogBytesNew, "application/json",
                digest_(catalogBytesNew), true);
    ctx.props.deleteProperty(CFG.cursorKey);
    stopPilotTrigger_();
    console.log("私有圖庫發布完成：" + source.pack.cases.length + " 案例，" +
                source.imageBytes + " PNG bytes");
  } finally {
    lock.releaseLock();
  }
}

/** Run this first: verify all 16 cases and SHA without calling Supabase. */
function validatePilotOnly() {
  const folderId = PropertiesService.getScriptProperties().getProperty("SOURCE_FOLDER_ID");
  if (!folderId) throw Error("請先設定 SOURCE_FOLDER_ID");
  const src = readPilot_(folderId);
  console.log("來源 QA 成功：" + src.pack.cases.length + " 案例、" +
              src.uploadImages.length + " 張 PNG、" + src.imageBytes +
              " bytes；尚未上傳任何檔案");
}

function installPilotTrigger() {
  const existing = ScriptApp.getProjectTriggers()
    .some(t => t.getHandlerFunction() === "syncPilot16");
  if (!existing) ScriptApp.newTrigger("syncPilot16").timeBased().everyMinutes(15).create();
  console.log("已設定 15 分鐘臨時同步（完成後自動停止）");
}

function stopPilotTrigger_() {
  ScriptApp.getProjectTriggers()
    .filter(t => t.getHandlerFunction() === "syncPilot16")
    .forEach(t => ScriptApp.deleteTrigger(t));
}
