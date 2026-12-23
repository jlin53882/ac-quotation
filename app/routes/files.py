# -*- coding: utf-8 -*-
"""照片/附件：上傳（Pillow 解碼→去 EXIF→重新編碼）、需登入的檔案存取、分類。"""
import asyncio
import hashlib
import io
import os
import sqlite3
import threading

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from PIL import Image, ImageOps, UnidentifiedImageError

import app.config as cfg
from app.api import any_user, audit, many, must, one, staff
from app.database import get_db, now_iso, tx

router = APIRouter(prefix="/api", tags=["files"])

MAX_UPLOAD = 25 * 1024 * 1024
MAX_PIXELS = 60_000_000
MAX_SIDE = 2000
THUMB = 480
TARGETS = {"address": "address_id", "unit": "unit_id", "case": "case_id", "work_order": "work_order_id",
           "quote_version": "quote_version_id", "decision": "decision_id", "payment": "payment_id"}
Image.MAX_IMAGE_PIXELS = MAX_PIXELS
_decode_slots = asyncio.Semaphore(2)


def _path(sha: str, thumb=False) -> str:
    d = os.path.join(cfg.UPLOAD_DIR, sha[:2], sha[2:4])
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{sha}{'_t' if thumb else ''}.jpg")


def _reencode(raw: bytes):
    try:
        im = Image.open(io.BytesIO(raw))
        if im.format not in ("JPEG", "PNG", "WEBP"):
            raise HTTPException(status_code=415, detail="只接受 JPEG / PNG / WebP 圖片")
        if im.size[0] * im.size[1] > MAX_PIXELS:  # 解碼前先擋（壓縮炸彈）
            raise HTTPException(status_code=413, detail="圖片尺寸過大")
        im.load()
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError):
        raise HTTPException(status_code=415, detail="無法辨識的圖片檔")
    im = ImageOps.exif_transpose(im)
    if im.mode not in ("RGB",):
        bg = Image.new("RGB", im.size, (255, 255, 255))
        im = im.convert("RGBA")
        bg.paste(im, mask=im.split()[3])
        im = bg
    if max(im.size) > MAX_SIDE:
        im.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85, optimize=True)  # 不帶 exif，GPS 一併移除
    return out.getvalue(), im.size


def _can_see(conn, user, aid) -> bool:
    if user["role"] != "tech":
        return True
    return bool(one(conn,
        "SELECT 1 x FROM attachment_links l JOIN work_orders w ON w.id=l.work_order_id WHERE l.attachment_id=? AND w.tech_id=?", (aid, user["id"])))


def _ensure_thumb(full: str, tp: str):
    """縮圖以暫存檔 + 原子替換寫入，避免並發請求讀到寫一半的檔案。"""
    if os.path.exists(tp):
        return
    tmp = f"{tp}.{os.getpid()}.{threading.get_ident()}.tmp"
    im = Image.open(full)
    im.thumbnail((THUMB, THUMB))
    im.save(tmp, "JPEG", quality=80)
    os.replace(tmp, tp)


@router.post("/attachments", status_code=201)
async def upload(file: UploadFile = File(...), target_type: str = Form(...), target_id: int = Form(...),
                 category: str = Form("其他"), caption: str = Form(""), client_uuid: str = Form(""),
                 user: dict = Depends(any_user)):
    if user["role"] == "viewer":
        raise HTTPException(status_code=403, detail="檢視者無法上傳")
    if target_type not in TARGETS:
        raise HTTPException(status_code=422, detail="上傳目標不正確")
    chunks, size = [], 0
    while True:
        b = await file.read(1024 * 1024)
        if not b:
            break
        size += len(b)
        if size > MAX_UPLOAD:
            raise HTTPException(status_code=413, detail="檔案超過 25MB")
        chunks.append(b)
    raw = b"".join(chunks)
    if not raw:
        raise HTTPException(status_code=422, detail="空檔案")
    async with _decode_slots:  # 限制同時解碼數；解碼放到執行緒，不阻塞事件迴圈
        data, (w, h) = await run_in_threadpool(_reencode, raw)
    sha = hashlib.sha256(data).hexdigest()
    col = TARGETS[target_type]
    with tx() as conn:
        # 權限：技師只能傳到自己的工單
        if user["role"] == "tech":
            if target_type != "work_order":
                raise HTTPException(status_code=403, detail="技師只能上傳到自己的工單")
            wo = must(conn, "SELECT tech_id,status FROM work_orders WHERE id=?", (target_id,), "工單不存在")
            if wo["tech_id"] != user["id"]:
                raise HTTPException(status_code=403, detail="這不是您的工單")
        table = {"address": "addresses", "unit": "units", "case": "cases", "work_order": "work_orders",
                 "quote_version": "quote_versions", "decision": "decisions", "payment": "payments"}[target_type]
        must(conn, f"SELECT id FROM {table} WHERE id=?", (target_id,), "上傳目標不存在")
        att = one(conn, "SELECT * FROM attachments WHERE client_uuid=?", (client_uuid,)) if client_uuid else None
        if att and (att["uploaded_by"] != user["id"] or att["sha256"] != sha):
            raise HTTPException(status_code=409, detail="client_uuid 已被使用（內容或上傳者不同）")
        if not att:
            p = _path(sha)
            if not os.path.exists(p):
                tmp = p + ".tmp"
                with open(tmp, "wb") as fh:
                    fh.write(data)
                os.replace(tmp, p)
            _ensure_thumb(p, _path(sha, True))
            aid = conn.execute("INSERT INTO attachments(sha256,mime,size,width,height,original_name,client_uuid,uploaded_by) VALUES (?,?,?,?,?,?,?,?)",
                               (sha, "image/jpeg", len(data), w, h, (file.filename or "")[:120], client_uuid or None, user["id"])).lastrowid
        else:
            aid = att["id"]
        try:
            lid = conn.execute(f"INSERT INTO attachment_links(attachment_id,category,caption,{col},created_by) VALUES (?,?,?,?,?)",
                               (aid, category, caption, target_id, user["id"])).lastrowid
        except sqlite3.IntegrityError:
            lid = one(conn, f"SELECT id FROM attachment_links WHERE attachment_id=? AND {col}=?", (aid, target_id))["id"]
        return {"attachment_id": aid, "link_id": lid}


class CasePhotoLinks(BaseModel):
    link_ids: list[int] = Field(min_length=1)


@router.post("/workorders/{wid}/case-photos")
def link_case_photos(wid: int, req: CasePhotoLinks, user: dict = Depends(staff)):
    with tx() as conn:
        w = must(conn, "SELECT case_id,status,wo_no FROM work_orders WHERE id=?", (wid,), "工單不存在")
        if w["status"] == "cancelled":
            raise HTTPException(status_code=409, detail="已取消的工單不能關聯照片")
        linked = 0
        for lid in dict.fromkeys(req.link_ids):
            photo = one(conn, "SELECT attachment_id,category,caption FROM attachment_links WHERE id=? AND case_id=?", (lid, w["case_id"]))
            if not photo:
                raise HTTPException(status_code=422, detail="只能關聯本案件的照片")
            added = conn.execute(
                "INSERT INTO attachment_links(attachment_id,category,caption,work_order_id,created_by) VALUES (?,?,?,?,?) "
                "ON CONFLICT(attachment_id,work_order_id) WHERE work_order_id IS NOT NULL DO NOTHING",
                (photo["attachment_id"], photo["category"], photo["caption"], wid, user["id"]),
            ).rowcount
            if added:
                linked += added
                audit(conn, user, "attachment", photo["attachment_id"], "link_workorder", w["wo_no"])
        return {"linked": linked}


@router.get("/files/{aid}")
def get_file(aid: int, thumb: int = 0, user: dict = Depends(any_user)):
    conn = get_db()
    try:
        a = must(conn, "SELECT * FROM attachments WHERE id=?", (aid,), "檔案不存在")
        if not _can_see(conn, user, aid):
            raise HTTPException(status_code=403, detail="無權限檢視此檔案")
    finally:
        conn.close()
    full = _path(a["sha256"])
    if not os.path.exists(full):
        raise HTTPException(status_code=404, detail="檔案遺失")
    if thumb:
        tp = _path(a["sha256"], True)
        _ensure_thumb(full, tp)
        full = tp
    return FileResponse(full, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})


class LinkPatch(BaseModel):
    category: str | None = None
    caption: str | None = None


@router.patch("/attachment-links/{lid}")
def patch_link(lid: int, req: LinkPatch, user: dict = Depends(any_user)):
    with tx() as conn:
        l = must(conn, "SELECT * FROM attachment_links WHERE id=?", (lid,), "照片不存在")
        _link_auth(conn, l, user)
        data = req.model_dump(exclude_none=True)
        if data:
            conn.execute(f"UPDATE attachment_links SET {', '.join(k + '=?' for k in data)} WHERE id=?", [*data.values(), lid])
        return {"ok": True}


def _link_auth(conn, l, user):
    if user["role"] == "viewer":
        raise HTTPException(status_code=403, detail="檢視者無法異動")
    if user["role"] == "tech":
        w = one(conn, "SELECT tech_id FROM work_orders WHERE id=?", (l["work_order_id"],)) if l["work_order_id"] else None
        if not w or w["tech_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="無權限")


@router.delete("/attachment-links/{lid}")
def delete_link(lid: int, user: dict = Depends(any_user)):
    with tx() as conn:
        l = must(conn, "SELECT * FROM attachment_links WHERE id=?", (lid,), "照片不存在")
        _link_auth(conn, l, user)
        used = conn.execute("SELECT COUNT(*) n FROM completion_report_photos p JOIN completion_reports r ON r.id=p.report_id "
                            "WHERE p.attachment_id=? AND r.work_order_id=?", (l["attachment_id"], l["work_order_id"] or -1)).fetchone()["n"]
        if used:
            raise HTTPException(status_code=409, detail="此照片已被完工報告選用，請先從報告移除")
        conn.execute("DELETE FROM attachment_links WHERE id=?", (lid,))
        audit(conn, user, "attachment", l["attachment_id"], "unlink")
        return {"ok": True}
