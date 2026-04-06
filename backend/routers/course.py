"""农业课程 API（学习 + 管理）。"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Form
from fastapi.responses import FileResponse
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import settings
from backend.database import get_db
from backend.models import FarmerBasic, Course, CourseVideo
from backend.schemas import (
    CourseSchema,
    CourseVideoSchema,
    CourseListResponse,
    CourseCreateRequest,
    CourseUpdateRequest,
    CourseVideoUpdateRequest,
)
from backend.security import get_current_user, require_admin

router = APIRouter(prefix="/api/courses", tags=["农业课程"])

_ALLOWED_CATEGORIES = {"planting", "livestock", "forestry"}


def _course_to_schema(course: Course, videos: list[CourseVideo]) -> CourseSchema:
    return CourseSchema(
        id=course.id,
        title=course.title,
        category=course.category,
        description=course.description,
        created_by=course.created_by,
        created_at=course.created_at,
        updated_at=course.updated_at,
        videos=[CourseVideoSchema.model_validate(v) for v in videos],
    )


async def _get_course_or_404(db: AsyncSession, course_id: int) -> Course:
    course = (
        await db.execute(
            select(Course).where(Course.id == course_id, Course.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if not course:
        raise HTTPException(status_code=404, detail="课程不存在")
    return course


async def _get_video_or_404(db: AsyncSession, video_id: int) -> CourseVideo:
    video = (
        await db.execute(
            select(CourseVideo).where(CourseVideo.id == video_id, CourseVideo.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="视频不存在")
    return video


@router.get("", response_model=CourseListResponse)
async def list_courses(
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=100),
    category: Optional[str] = Query(default=None),
    keyword: Optional[str] = Query(default=None),
    _: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """所有已登录用户可浏览课程与视频。"""
    query = select(Course).where(Course.is_deleted.is_(False))
    count_query = select(func.count()).select_from(Course).where(Course.is_deleted.is_(False))

    if category:
        if category not in _ALLOWED_CATEGORIES:
            raise HTTPException(status_code=400, detail="课程分类无效")
        query = query.where(Course.category == category)
        count_query = count_query.where(Course.category == category)

    if keyword:
        like = f"%{keyword.strip()}%"
        cond = Course.title.ilike(like) | Course.description.ilike(like)
        query = query.where(cond)
        count_query = count_query.where(cond)

    total = (await db.execute(count_query)).scalar() or 0
    courses = (
        await db.execute(
            query.order_by(Course.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    ).scalars().all()

    ids = [c.id for c in courses]
    videos_by_course: dict[int, list[CourseVideo]] = {cid: [] for cid in ids}
    if ids:
        videos = (
            await db.execute(
                select(CourseVideo)
                .where(CourseVideo.course_id.in_(ids), CourseVideo.is_deleted.is_(False))
                .order_by(CourseVideo.sort_order.asc(), CourseVideo.created_at.desc())
            )
        ).scalars().all()
        for v in videos:
            videos_by_course.setdefault(v.course_id, []).append(v)

    return CourseListResponse(
        total=total,
        page=page,
        page_size=page_size,
        data=[_course_to_schema(c, videos_by_course.get(c.id, [])) for c in courses],
    )


@router.get("/{course_id}", response_model=CourseSchema)
async def get_course(
    course_id: int,
    _: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    course = await _get_course_or_404(db, course_id)
    videos = (
        await db.execute(
            select(CourseVideo)
            .where(CourseVideo.course_id == course_id, CourseVideo.is_deleted.is_(False))
            .order_by(CourseVideo.sort_order.asc(), CourseVideo.created_at.desc())
        )
    ).scalars().all()
    return _course_to_schema(course, videos)


@router.post("", response_model=dict)
async def create_course(
    req: CourseCreateRequest,
    current_admin: FarmerBasic = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if not req.title.strip():
        raise HTTPException(status_code=400, detail="课程名称不能为空")

    course = Course(
        title=req.title.strip(),
        category=req.category,
        description=(req.description or "").strip() or None,
        created_by=current_admin.farmer_id,
        is_deleted=False,
    )
    db.add(course)
    await db.commit()
    await db.refresh(course)
    return {"message": "课程创建成功", "id": course.id}


@router.put("/{course_id}", response_model=dict)
async def update_course(
    course_id: int,
    req: CourseUpdateRequest,
    _: FarmerBasic = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    course = await _get_course_or_404(db, course_id)
    updates = req.model_dump(exclude_none=True)
    if "title" in updates:
        updates["title"] = updates["title"].strip()
        if not updates["title"]:
            raise HTTPException(status_code=400, detail="课程名称不能为空")
    if "description" in updates:
        updates["description"] = (updates["description"] or "").strip() or None

    for k, v in updates.items():
        setattr(course, k, v)

    await db.commit()
    return {"message": "课程更新成功"}


@router.delete("/{course_id}", response_model=dict)
async def delete_course(
    course_id: int,
    _: FarmerBasic = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    course = await _get_course_or_404(db, course_id)
    course.is_deleted = True
    videos = (
        await db.execute(
            select(CourseVideo).where(CourseVideo.course_id == course.id, CourseVideo.is_deleted.is_(False))
        )
    ).scalars().all()
    for v in videos:
        v.is_deleted = True

    await db.commit()
    return {"message": "课程已删除（软删除）"}


@router.post("/{course_id}/videos/upload", response_model=dict)
async def upload_course_video(
    course_id: int,
    title: str = Form(...),
    description: Optional[str] = Form(default=None),
    sort_order: int = Form(default=0),
    video_file: UploadFile = File(...),
    _: FarmerBasic = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    await _get_course_or_404(db, course_id)

    if not title.strip():
        raise HTTPException(status_code=400, detail="视频标题不能为空")

    if not video_file.filename:
        raise HTTPException(status_code=400, detail="上传文件名为空")
    if not (video_file.content_type or "").startswith("video/"):
        raise HTTPException(status_code=400, detail="仅支持视频文件上传")

    upload_root = Path(settings.COURSE_UPLOAD_DIR)
    upload_root.mkdir(parents=True, exist_ok=True)

    ext = Path(video_file.filename).suffix or ".mp4"
    safe_name = f"{uuid.uuid4().hex}{ext}"
    file_path = upload_root / safe_name

    size_limit = settings.COURSE_VIDEO_MAX_MB * 1024 * 1024
    total_size = 0
    with file_path.open("wb") as f:
        while True:
            chunk = await video_file.read(1024 * 1024)
            if not chunk:
                break
            total_size += len(chunk)
            if total_size > size_limit:
                f.close()
                if file_path.exists():
                    file_path.unlink(missing_ok=True)
                raise HTTPException(status_code=400, detail=f"视频大小不能超过 {settings.COURSE_VIDEO_MAX_MB}MB")
            f.write(chunk)

    video = CourseVideo(
        course_id=course_id,
        title=title.strip(),
        description=(description or "").strip() or None,
        file_name=video_file.filename,
        file_path=str(file_path),
        content_type=video_file.content_type or "video/mp4",
        file_size=total_size,
        sort_order=sort_order,
        is_deleted=False,
    )
    db.add(video)
    await db.commit()
    await db.refresh(video)

    return {"message": "视频上传成功", "video_id": video.id}


@router.put("/videos/{video_id}", response_model=dict)
async def update_course_video(
    video_id: int,
    req: CourseVideoUpdateRequest,
    _: FarmerBasic = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    video = await _get_video_or_404(db, video_id)
    updates = req.model_dump(exclude_none=True)
    if "title" in updates:
        updates["title"] = updates["title"].strip()
        if not updates["title"]:
            raise HTTPException(status_code=400, detail="视频标题不能为空")
    if "description" in updates:
        updates["description"] = (updates["description"] or "").strip() or None

    for k, v in updates.items():
        setattr(video, k, v)

    await db.commit()
    return {"message": "视频信息更新成功"}


@router.delete("/videos/{video_id}", response_model=dict)
async def delete_course_video(
    video_id: int,
    _: FarmerBasic = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    video = await _get_video_or_404(db, video_id)
    video.is_deleted = True

    # 软删除记录，物理文件可保留用于审计与恢复
    await db.commit()
    return {"message": "视频已删除（软删除）"}


@router.get("/videos/{video_id}/stream")
async def stream_course_video(
    video_id: int,
    _: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """受 JWT 保护的视频播放接口。"""
    video = await _get_video_or_404(db, video_id)
    course = await _get_course_or_404(db, video.course_id)
    if course.is_deleted:
        raise HTTPException(status_code=404, detail="课程不存在")

    path = Path(video.file_path)
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail="视频文件不存在")

    return FileResponse(
        path=str(path),
        media_type=video.content_type or "video/mp4",
        filename=video.file_name,
    )



