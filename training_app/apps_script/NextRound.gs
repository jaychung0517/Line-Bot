/**
 * Kline Next Round | 2026-11-18 | first-stage success-only: 320 cases (7 private ZIP packs)
 *
 * IMPORTANT: copy this as a SECOND Apps Script file NextRound.gs alongside
 * the existing Code.gs. Uses the existing props_(), digest_(), fetchPrivate_(),
 * putPrivate_() and LockService. Does NOT touch the original 16-case workflow.
 *
 * Script Properties additionally require:
 *    NEW_ROUND_FOLDER_ID = the private Drive folder containing success ZIP packs
 * Existing SOURCE_FOLDER_ID, SUPABASE_URL and SUPABASE_SECRET_KEY remain unchanged.
 *
 * Archive labels are EXPLORATORY_ONLY. Do not expose archive or catalog publicly.
 */
const NEXT_ROUND = Object.freeze({
  folderProperty: "NEW_ROUND_FOLDER_ID",
  zipMaxBytes: 35000000,
  singleImageMax: 3000000,
  maxPerRun: 24,
  qaCursorKey: "KLINE_N2_QA_SUCCESS_CURSOR",
  qaApprovedKey: "KLINE_N2_QA_SUCCESS_APPROVED",
  maxActiveBytes: 800000000,
  cursorPrefix: "KLINE_N2_CURSOR_",
  catalogFormat: "KLINE_PRIVATE_CATALOG_V1",
  manifestFormat: "KLINE_PRIVATE_PACK_V1",
  batchIds: [
    "qa20261118-success-01", "qa20261118-success-02",
    "qa20261118-success-03", "qa20261118-success-04",
    "qa20261118-success-extra-01", "qa20261118-success-extra-02",
    "qa20261118-success-extra-03",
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
  const usedIDs = {}, usedEvents = {};
  const images = [];
  for (const row of pack.cases) {
    const cid = String(row.chart_id || "");
    const code = String(row.code || "");
    if (!/^CH_[0-9]{4,8}$/.test(cid) || usedIDs[cid]) throw Error("匿名 ID 重複或不合法");
    if (!/^[0-9]{4,6}$/.test(code)) throw Error("股票代碼不合法");
    if (!/^\d{4}-\d{2}-\d{2}$/.test(String(row.T || "")) || usedEvents[code+"|"+row.T])
      throw Error("訊號日格式錯誤或同股票同日重複");
    if (row.case_class !== "success" && row.case_class !== "failure") throw Error("案例分類不支援");
    if (row.split !== "TRAIN" && row.split !== "VALIDATION") throw Error("分組資訊錯誤");
    usedIDs[cid] = true; usedEvents[code+"|"+row.T] = true;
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
  // Stage 1 is exclusively a success TRAIN pool. Failure, 1-2R and
  // holdout ZIPs remain archived in Drive and CANNOT enter this publisher.
  const expectedCount = id === "qa20261118-success-extra-03" ? 20 : 50;
  if (pack.cases.length !== expectedCount ||
      pack.cases.some(x => x.case_class !== "success" || x.split !== "TRAIN")) {
    throw Error("只允許已通過 QA 的第一階段成功訓練案例");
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
  const priorEvents = {}, priorIDs = {}, validationCodes = {};
  for (const b of catalog.packs) {
    const manifest = nrJson_(
      fetchPrivate_(ctx, "packs/" + b.batch_id + "/manifest.json", false),
      "published pack"
    );
    for (const row of manifest.cases) {
      priorEvents[row.code + "|" + row.T] = true;
      priorIDs[row.chart_id] = true;
      if (row.split === "VALIDATION") validationCodes[row.code] = true;
    }
  }
  for (const row of pack.cases) {
    if (row.split !== "TRAIN" || row.case_class !== "success" ||
        priorEvents[row.code + "|" + row.T] || priorIDs[row.chart_id] ||
        validationCodes[row.code]) {
      throw Error("新批與已發布圖庫之案例 ID／事件重複，或與驗收股票交叉");
    }
  }
}

/** Read-only: at most ONE ZIP per execution to stay under Apps Script's
 *  per-execution runtime limit. Repeat 7 times before enabling sync.
 *  Each ZIP is checked again during publication, so post-QA tampering fails.
 */
function validateNextRoundOnly() {
  const props = PropertiesService.getScriptProperties();
  const n = Math.max(0, Math.min(
    Number(props.getProperty(NEXT_ROUND.qaCursorKey) || 0),
    NEXT_ROUND.batchIds.length
  ));
  if (n >= NEXT_ROUND.batchIds.length) {
    props.setProperty(NEXT_ROUND.qaApprovedKey, "passed");
    console.log("已完成第一階段 7 批 / 320 成功案例來源 QA；不包含失敗組及 1R-2R");
    return;
  }
  const id = NEXT_ROUND.batchIds[n];
  const b = nrValidatePack_(id);
  const expected = id.endsWith("extra-03") ? 20 : 50;
  if (b.pack.cases.length !== expected || b.images.length !== expected * 2) {
    throw Error("批次數量驗證失敗：" + id);
  }
  props.setProperty(NEXT_ROUND.qaCursorKey, String(n + 1));
  if (n + 1 === NEXT_ROUND.batchIds.length) {
    props.setProperty(NEXT_ROUND.qaApprovedKey, "passed");
    console.log("第一階段來源 QA 全部通過：7 包，320 題，640 PNG；尚未上傳");
  } else {
    console.log("來源 QA 已通過：" + (n + 1) + " / 7，批次 " + id + "；尚未上傳");
  }
}

/** Upload at most 24 pictures; publish manifest and catalog only on success. */
function syncNextRound() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(10000)) throw Error("另一個同步流程仍在執行");
  try {
    const ctx = props_();
    if (ctx.props.getProperty(NEXT_ROUND.qaApprovedKey) !== "passed") {
      throw Error("第一階段尚未完成 7 批來源驗證；請先反覆執行 validateNextRoundOnly");
    }
    const catalog = nrCatalog_(ctx);
    const nextID = NEXT_ROUND.batchIds.find(id =>
      !catalog.packs.some(p => p.batch_id === id));
    if (!nextID) {
      console.log("第一階段全部 7 批成功圖庫已發布，無需再上傳");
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
      console.log("第一階段成功 320 案例同步完成，失敗與 1-2R 未啟用");
    }
  } finally {
    lock.releaseLock();
  }
}

/** Optional: run only after validateNextRoundOnly passes. */
function installNextRoundTrigger() {
  const has = ScriptApp.getProjectTriggers()
    .some(t => t.getHandlerFunction() === "syncNextRound");
  if (!has) ScriptApp.newTrigger("syncNextRound").timeBased().everyMinutes(5).create();
  console.log("每 5 分鐘分批同步第一階段成功組，完成後自動移除排程");
}

function stopNextRoundTrigger() {
  ScriptApp.getProjectTriggers()
    .filter(t => t.getHandlerFunction() === "syncNextRound")
    .forEach(t => ScriptApp.deleteTrigger(t));
}
