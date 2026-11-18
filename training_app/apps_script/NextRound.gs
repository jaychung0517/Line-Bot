/**
 * Kline Next Round | 2026-11-18 | 440 cases (9 private ZIP packs)
 *
 * IMPORTANT: copy this as a SECOND Apps Script file NextRound.gs alongside
 * the existing Code.gs. Uses the existing props_(), digest_(), fetchPrivate_(),
 * putPrivate_() and LockService. Does NOT touch the original 16-case workflow.
 *
 * Script Properties additionally require:
 *    NEW_ROUND_FOLDER_ID = the private Drive folder containing 9 zip packs
 * Existing SOURCE_FOLDER_ID, SUPABASE_URL and SUPABASE_SECRET_KEY remain unchanged.
 *
 * Archive labels are EXPLORATORY_ONLY. Do not expose archive or catalog publicly.
 */
const NEXT_ROUND = Object.freeze({
  folderProperty: "NEW_ROUND_FOLDER_ID",
  zipMaxBytes: 35000000,
  singleImageMax: 3000000,
  maxPerRun: 16,
  maxActiveBytes: 800000000,
  cursorPrefix: "KLINE_N2_CURSOR_",
  catalogFormat: "KLINE_PRIVATE_CATALOG_V1",
  manifestFormat: "KLINE_PRIVATE_PACK_V1",
  batchIds: [
    "qa20261118-success-01", "qa20261118-success-02",
    "qa20261118-success-03", "qa20261118-success-04",
    "qa20261118-failure-01", "qa20261118-failure-02",
    "qa20261118-failure-03", "qa20261118-failure-04",
    "qa20261118-holdout-01",
  ],
});

function nrJson_(bytes, description) {
  try {
    return JSON.parse(Utilities.newBlob(bytes).getDataAsString("UTF-8"));
  } catch (e) {
    throw Error("私有圖庫 JSON 不可解析：" + description);
  }
}

function nrGetZip_(id) {
  if (NEXT_ROUND.batchIds.indexOf(id) < 0) throw Error("未列入允許清單的批次");
  const folderId = PropertiesService.getScriptProperties().getProperty(NEXT_ROUND.folderProperty);
  if (!/^[A-Za-z0-9_-]{10,}$/.test(String(folderId || ""))) {
    throw Error("請先設定 NEW_ROUND_FOLDER_ID");
  }
  const files = DriveApp.getFolderById(folderId).getFilesByName(id + ".zip");
  if (!files.hasNext()) throw Error("Drive 缺少批次 ZIP：" + id);
  const file = files.next();
  if (files.hasNext()) throw Error("Drive 同名批次不唯一：" + id);
  if (file.getSize() > NEXT_ROUND.zipMaxBytes) throw Error("ZIP 大於 35MB：" + id);
  const parts = {};
  Utilities.unzip(file.getBlob()).forEach(blob => {
    const n = blob.getName();
    if (!/^[A-Za-z0-9_./-]+$/.test(n) || n.indexOf("..") !== -1 || n in parts) {
      throw Error("ZIP 內檔案名稱錯誤或重複");
    }
    parts[n] = blob;
  });
  return parts;
}

function nrValidatePack_(id) {
  const files = nrGetZip_(id);
  for (const path of ["qa/pack_manifest.json","qa/source_selection_manifest.json","qa/batch_audit.json"]) {
    if (!(path in files)) throw Error("圖庫 ZIP 缺少：" + path);
  }
  const packBytes = files["qa/pack_manifest.json"].getBytes();
  const pack = nrJson_(packBytes, "pack manifest");
  const audit = nrJson_(files["qa/batch_audit.json"].getBytes(), "QA audit");
  const sourceBytes = files["qa/source_selection_manifest.json"].getBytes();
  if (pack.format !== NEXT_ROUND.manifestFormat || pack.batch_id !== id) {
    throw Error("批次 manifest 版本或 ID 不正確");
  }
  if (digest_(sourceBytes) !== pack.source_manifest_sha256) {
    throw Error("來源選樣規格 SHA256 不符");
  }
  if (audit.source_manifest_sha256 !== pack.source_manifest_sha256) {
    throw Error("來源 manifest QA 不一致");
  }
  if (!Array.isArray(pack.cases) || pack.cases.length < 1 || pack.cases.length > 50) {
    throw Error("案例數量不在 1～50 安全範圍");
  }
  if (!audit.all_png_sha256 || typeof audit.all_png_sha256 !== "object") {
    throw Error("圖片來源 QA manifest 不完整");
  }
  const usedIDs = {}, usedCodes = {};
  const images = [];
  for (const row of pack.cases) {
    const cid = String(row.chart_id || "");
    const code = String(row.code || "");
    if (!/^CH_[0-9]{4,8}$/.test(cid) || usedIDs[cid]) throw Error("匿名 ID 重複或不合法");
    if (!/^[0-9]{4,6}$/.test(code) || usedCodes[code]) throw Error("股票代碼重複或不合法");
    if (!/^\d{4}-\d{2}-\d{2}$/.test(String(row.T || ""))) throw Error("訊號日格式不符");
    if (row.case_class !== "success" && row.case_class !== "failure") throw Error("案例分類不支援");
    if (row.split !== "TRAIN" && row.split !== "VALIDATION") throw Error("分組資訊錯誤");
    usedIDs[cid] = true; usedCodes[code] = true;
    for (const view of ["blind","reveal"]) {
      const path = String(row[view + "_image"] || "");
      const prefix = "packs/" + id + "/" + view + "/";
      const localPath = path.substring(("packs/" + id + "/").length);
      const sha = String(row[view + "_sha256"] || "");
      if (!path.startsWith(prefix) || !/^blind\/CH_[0-9]{4,8}_blind_v2\.png$|^reveal\/CH_[0-9]{4,8}_reveal_v2\.png$/.test(localPath) ||
          localPath.indexOf(cid + "_" + view) < 0 || !/^[a-f0-9]{64}$/.test(sha) ||
          !(localPath in files)) throw Error("圖片檔案索引不一致：" + cid);
      const bytes = files[localPath].getBytes();
      if (bytes.length > NEXT_ROUND.singleImageMax || digest_(bytes) !== sha ||
          audit.all_png_sha256[localPath] !== sha) {
        throw Error("圖片 SHA256 不符合：" + cid);
      }
      images.push({path: path, sha: sha, bytes: bytes});
    }
  }
  if (audit.image_count !== images.length ||
      audit.total_png_bytes !== images.reduce((a, x) => a + x.bytes.length, 0)) {
    throw Error("圖片數量或容量 QA 不符");
  }
  const expectedCategory = id.indexOf("-success-") >= 0 ? "success" :
                           id.indexOf("-failure-") >= 0 ? "failure" : "holdout";
  if (expectedCategory === "holdout") {
    if (pack.cases.length !== 40 ||
        pack.cases.filter(x => x.case_class === "success").length !== 20 ||
        pack.cases.filter(x => x.case_class === "failure").length !== 20 ||
        pack.cases.some(x => x.split !== "VALIDATION")) {
      throw Error("匿名混合驗收批次數量不符");
    }
  } else if (pack.cases.length !== 50 ||
             pack.cases.some(x => x.case_class !== expectedCategory || x.split !== "TRAIN")) {
    throw Error("訓練批次類別、數量或 split 不符");
  }
  return {pack: pack, images: images, imageBytes: audit.total_png_bytes};
}

function nrCatalog_(ctx) {
  const existing = fetchPrivate_(ctx, "catalog.json", false);
  const data = nrJson_(existing, "published catalog");
  if (data.format !== NEXT_ROUND.catalogFormat || !Array.isArray(data.packs)) {
    throw Error("現有 Supabase catalog 無法安全追加");
  }
  return data;
}

function nrAssertNoDuplicates_(ctx, catalog, pack) {
  const oldEventKeys = {}, oldIDs = {}, oldStockCodes = {};
  for (const b of catalog.packs) {
    const manifest = nrJson_(fetchPrivate_(ctx,"packs/" + b.batch_id + "/manifest.json",false),
                              "published pack");
    for (const row of manifest.cases) {
      oldEventKeys[row.code + "|" + row.T] = true;
      oldIDs[row.chart_id] = true;
      oldStockCodes[row.code] = true;
    }
  }
  // The new selection deliberately reserves entirely distinct tickers, not
  // only distinct signal dates, so no validation shares a stock with training.
  for (const row of pack.cases) {
    if (oldEventKeys[row.code + "|" + row.T] || oldIDs[row.chart_id] || oldStockCodes[row.code]) {
      throw Error("新舊批次重複股票／訊號，停止避免驗收洩漏");
    }
  }
}

/** Read-only; validates all 9 ZIP bundles in Drive and prints aggregate counts. */
function validateNextRoundOnly() {
  let n = 0, imgCount = 0, bytes = 0;
  const allCodes = {};
  for (const id of NEXT_ROUND.batchIds) {
    const b = nrValidatePack_(id);
    for (const row of b.pack.cases) {
      if (allCodes[row.code]) throw Error("新批次跨 ZIP 重複股票：" + row.code);
      allCodes[row.code] = true;
    }
    n += b.pack.cases.length;
    imgCount += b.images.length;
    bytes += b.imageBytes;
    console.log("來源驗證：" + id + " / " + b.pack.cases.length + " 案例");
  }
  if (n !== 440 || imgCount !== 880 || bytes > NEXT_ROUND.maxActiveBytes) {
    throw Error("新一輪批次總數或容量超出已批准規格");
  }
  console.log("離線來源 QA 完成：" + n + " 案例、" + imgCount +
              " 張 PNG、" + bytes + " bytes；尚未上傳");
}

/** Upload up to 16 pictures; publish each batch manifest and catalog LAST. */
function syncNextRound() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(10000)) throw Error("另一個同步流程仍在執行");
  try {
    const ctx = props_();
    const catalog = nrCatalog_(ctx);
    const nextID = NEXT_ROUND.batchIds.find(id =>
      !catalog.packs.some(p => p.batch_id === id));
    if (!nextID) {
      console.log("全部 9 批圖庫已發布，無需再上傳");
      stopNextRoundTrigger();
      return;
    }
    const bundle = nrValidatePack_(nextID);
    nrAssertNoDuplicates_(ctx, catalog, bundle.pack);
    const cumulative = catalog.packs.reduce((sum,p) => sum + Number(p.image_bytes || 0),0);
    if (cumulative + bundle.imageBytes > NEXT_ROUND.maxActiveBytes) {
      throw Error("超過 800MB 圖庫容量安全預算，禁止自動刪除或上傳");
    }
    const cursorKey = NEXT_ROUND.cursorPrefix + nextID;
    const start = Math.max(0,Math.min(bundle.images.length,Number(ctx.props.getProperty(cursorKey) || 0)));
    const stop = Math.min(bundle.images.length,start + NEXT_ROUND.maxPerRun);
    for (let i=start; i<stop; i++) {
      const x = bundle.images[i];
      putPrivate_(ctx,x.path,x.bytes,"image/png",x.sha,false);
      ctx.props.setProperty(cursorKey,String(i+1));
    }
    console.log("上傳 " + nextID + "： " + stop + " / " + bundle.images.length);
    if (stop < bundle.images.length) return;
    const packBytes = Utilities.newBlob(JSON.stringify(bundle.pack)).getBytes();
    const packSha = digest_(packBytes);
    putPrivate_(ctx,"packs/" + nextID + "/manifest.json",packBytes,"application/json",packSha,false);
    catalog.packs.push({
      batch_id: nextID,manifest_sha256: packSha,
      case_count: bundle.pack.cases.length,image_bytes: bundle.imageBytes
    });
    const catalogBytes = Utilities.newBlob(JSON.stringify(catalog)).getBytes();
    putPrivate_(ctx,"catalog.json",catalogBytes,"application/json",digest_(catalogBytes),true);
    ctx.props.deleteProperty(cursorKey);
    console.log("已發布批次 " + nextID + "，目前 catalog 共 " + catalog.packs.length + " 批");
    if (NEXT_ROUND.batchIds.every(id => catalog.packs.some(p => p.batch_id === id))) {
      stopNextRoundTrigger();
      console.log("新一輪 440 案例同步完成");
    }
  } finally {
    lock.releaseLock();
  }
}

/** Optional: run only after validateNextRoundOnly passes. */
function installNextRoundTrigger() {
  const has = ScriptApp.getProjectTriggers()
    .some(t => t.getHandlerFunction() === "syncNextRound");
  if (!has) ScriptApp.newTrigger("syncNextRound").timeBased().everyMinutes(15).create();
  console.log("每 15 分鐘分批同步，完成後自動移除排程");
}

function stopNextRoundTrigger() {
  ScriptApp.getProjectTriggers()
    .filter(t => t.getHandlerFunction() === "syncNextRound")
    .forEach(t => ScriptApp.deleteTrigger(t));
}
