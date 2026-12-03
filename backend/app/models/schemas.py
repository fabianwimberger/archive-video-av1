"""Pydantic schemas for API requests and responses."""

import json
from datetime import datetime
from enum import StrEnum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.config import settings
from app.utils.validation import (
    normalize_file_mode,
    normalize_language_list,
    normalize_url,
    normalize_url_list,
)


class ConversionSettings(BaseModel):
    crf: int = Field(default=26, ge=0, le=51, description="Constant Rate Factor (0-51)")
    encoder_preset: int = Field(
        default=4, ge=0, le=13, description="Encoding preset (0=slowest, 13=fastest)"
    )
    svt_params: Optional[str] = Field(
        default="tune=1:enable-variance-boost=1:tf-strength=1:sharpness=1:enable-restoration=1:enable-qm=1:qm-min=0:qm-max=15:chroma-qm-min=8:chroma-qm-max=15",
        description="SVT-AV1 parameters (optional, empty for no extra params)",
    )
    audio_bitrate: str = Field(default="96k", description="Audio bitrate")
    skip_crop_detect: bool = Field(
        default=False, description="Skip automatic crop detection"
    )
    max_resolution: int = Field(
        default=1080, description="Maximum output height (720, 1080, 2160)"
    )


class PresetBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    description: Optional[str] = None
    crf: int = Field(..., ge=0, le=51)
    encoder_preset: int = Field(..., ge=0, le=13)
    svt_params: Optional[str] = ""
    audio_bitrate: str = Field(..., pattern=r"^\d+[kK]$")
    skip_crop_detect: bool = False
    max_resolution: int = Field(...)


class PresetCreate(PresetBase):
    pass


class PresetUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=64)
    description: Optional[str] = None
    crf: Optional[int] = Field(default=None, ge=0, le=51)
    encoder_preset: Optional[int] = Field(default=None, ge=0, le=13)
    svt_params: Optional[str] = None
    audio_bitrate: Optional[str] = Field(default=None, pattern=r"^\d+[kK]$")
    skip_crop_detect: Optional[bool] = None
    max_resolution: Optional[int] = None


class PresetResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    is_builtin: bool
    crf: int
    encoder_preset: int
    svt_params: Optional[str] = None
    audio_bitrate: str
    skip_crop_detect: bool
    max_resolution: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    is_default: bool = False

    model_config = ConfigDict(from_attributes=True)


class JobCreate(BaseModel):
    source_file: str
    preset_id: Optional[int] = None
    settings: Optional[ConversionSettings] = None
    # Preset ids are node-local, so peers pass resolved settings plus the name.
    preset_name_snapshot: Optional[str] = Field(default=None, max_length=128)
    notes: Optional[str] = None
    local_only: bool = False
    cluster_job_id: Optional[str] = Field(default=None, max_length=128)
    cluster_origin_node_id: Optional[str] = None
    cluster_origin_job_id: Optional[int] = None

    @model_validator(mode="after")
    def check_preset_or_settings(self):
        if self.preset_id is None and self.settings is None:
            raise ValueError("At least one of preset_id or settings is required")
        return self


class JobBatchCreate(BaseModel):
    files: list[str]
    preset_id: Optional[int] = None
    settings: Optional[ConversionSettings] = None
    # Preset ids are node-local, so a forwarded batch passes the resolved name.
    preset_name_snapshot: Optional[str] = Field(default=None, max_length=128)
    notes: Optional[str] = None
    local_only: bool = False

    @model_validator(mode="after")
    def check_preset_or_settings(self):
        if self.preset_id is None and self.settings is None:
            raise ValueError("At least one of preset_id or settings is required")
        return self


class JobResponse(BaseModel):
    id: int
    cluster_job_id: Optional[str] = None
    source_file: str
    output_file: str
    preset_id: Optional[int] = None
    preset_name_snapshot: Optional[str] = None
    settings: dict
    notes: Optional[str] = None
    queue_position: Optional[int] = None
    status: str
    assigned_worker_id: Optional[str] = None
    assigned_worker_name: Optional[str] = None
    assigned_worker_url: Optional[str] = None
    remote_job_id: Optional[int] = None
    cluster_node_id: Optional[str] = None
    cluster_node_name: Optional[str] = None
    cluster_node_url: Optional[str] = None
    progress_percent: float
    eta_seconds: Optional[int] = None
    current_fps: Optional[float] = None
    created_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    log: str
    source_size_bytes: Optional[int] = None
    output_size_bytes: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def model_validate(cls, obj, **kwargs):
        data = {
            "id": getattr(obj, "id", None),
            "cluster_job_id": getattr(obj, "cluster_job_id", None),
            "source_file": getattr(obj, "source_file", None),
            "output_file": getattr(obj, "output_file", None),
            "preset_id": getattr(obj, "preset_id", None),
            "preset_name_snapshot": getattr(obj, "preset_name_snapshot", None),
            "settings": getattr(obj, "settings", None),
            "notes": getattr(obj, "notes", None),
            "queue_position": getattr(obj, "queue_position", None),
            "status": getattr(obj, "status", None),
            "assigned_worker_id": getattr(obj, "assigned_worker_id", None),
            "assigned_worker_name": getattr(obj, "assigned_worker_name", None),
            "assigned_worker_url": getattr(obj, "assigned_worker_url", None),
            "remote_job_id": getattr(obj, "remote_job_id", None),
            "cluster_node_id": getattr(obj, "cluster_node_id", None)
            or settings.DISTRIBUTED_NODE_ID,
            "cluster_node_name": getattr(obj, "cluster_node_name", None)
            or settings.DISTRIBUTED_NODE_NAME,
            "cluster_node_url": getattr(obj, "cluster_node_url", None),
            "progress_percent": getattr(obj, "progress_percent", None),
            "eta_seconds": getattr(obj, "eta_seconds", None),
            "current_fps": getattr(obj, "current_fps", None),
            "created_at": getattr(obj, "created_at", None),
            "started_at": getattr(obj, "started_at", None),
            "completed_at": getattr(obj, "completed_at", None),
            "error_message": getattr(obj, "error_message", None),
            "log": getattr(obj, "log", None),
            "source_size_bytes": getattr(obj, "source_size_bytes", None),
            "output_size_bytes": getattr(obj, "output_size_bytes", None),
        }
        if isinstance(data.get("settings"), str):
            try:
                data["settings"] = (
                    json.loads(data["settings"]) if data["settings"] else {}
                )
            except json.JSONDecodeError:
                data["settings"] = {}
        return cls(**data)


class JobListResponse(BaseModel):
    jobs: list[JobResponse]
    total: int


class JobCreateResponse(BaseModel):
    job_ids: list[int]


class JobPatchRequest(BaseModel):
    notes: Optional[str] = None


class JobPositionPatchRequest(BaseModel):
    absolute: int = Field(..., ge=1, description="Target queue position (1-indexed)")


class QueueStatusResponse(BaseModel):
    paused: bool
    active_job_id: Optional[int] = None
    pending_count: int


class ClusterPeerResponse(BaseModel):
    node_id: str
    node_name: str
    base_url: str
    last_seen_seconds: float


class ClusterStatusResponse(BaseModel):
    enabled: bool
    node_id: str
    node_name: str
    public_url: str
    leader_url: Optional[str] = None
    is_leader: bool
    leader_age_seconds: Optional[float] = None
    pending_count: int
    active_job_id: Optional[int] = None
    peers: list[ClusterPeerResponse]


class LedgerJob(BaseModel):
    cluster_job_id: str
    cluster_origin_node_id: str
    cluster_origin_job_id: int
    source_file: str
    output_file: str
    preset_id: Optional[int] = None
    preset_name_snapshot: Optional[str] = None
    settings: str
    notes: Optional[str] = None
    queue_position: Optional[int] = None
    status: str
    assigned_worker_id: Optional[str] = None
    assigned_worker_name: Optional[str] = None
    assigned_worker_url: Optional[str] = None
    remote_job_id: Optional[int] = None
    requeue_count: int = 0
    progress_percent: float = 0.0
    eta_seconds: Optional[int] = None
    current_fps: Optional[float] = None
    created_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    source_size_bytes: Optional[int] = None
    output_size_bytes: Optional[int] = None


class PeerLeaveRequest(BaseModel):
    node_id: str


class ReconcileRequest(BaseModel):
    cluster_job_ids: list[str]


class PresetExportDocument(BaseModel):
    format: str
    version: int
    exported_at: str
    presets: list[dict]


class PresetImportResponse(BaseModel):
    imported: list[str]
    skipped: list[str]
    renamed: list[dict]
    errors: list[dict]


class AudioTrackMode(StrEnum):
    PREFERRED = "preferred"
    ALL = "all"


class SubtitleTrackMode(StrEnum):
    PREFERRED = "preferred"
    ALL = "all"
    NONE = "none"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class SettingsUpdate(BaseModel):
    AUDIO_TRACK_MODE: Optional[AudioTrackMode] = None
    SUBTITLE_TRACK_MODE: Optional[SubtitleTrackMode] = None
    PREFERRED_AUDIO_LANGUAGES: Optional[str] = None
    PREFERRED_SUBTITLE_LANGUAGES: Optional[str] = None
    OUTPUT_FILE_MODE: Optional[str] = None
    PUID: Optional[int] = Field(default=None, ge=0, le=65535)
    PGID: Optional[int] = Field(default=None, ge=0, le=65535)
    LOG_LEVEL: Optional[LogLevel] = None
    JOB_HISTORY_RETENTION_DAYS: Optional[int] = Field(default=None, ge=0)
    JOB_HISTORY_MAX_ROWS: Optional[int] = Field(default=None, ge=0)
    DISTRIBUTED_ENABLED: Optional[bool] = None
    DISTRIBUTED_NODE_NAME: Optional[str] = None
    DISTRIBUTED_PUBLIC_URL: Optional[str] = None
    DISTRIBUTED_LEADER_URL: Optional[str] = None
    DISTRIBUTED_PEERS: Optional[str] = None

    @field_validator("PUID", "PGID", mode="before")
    @classmethod
    def empty_owner_is_none(cls, value):
        if value is None or value == "":
            return None
        return value

    @field_validator("PREFERRED_AUDIO_LANGUAGES", "PREFERRED_SUBTITLE_LANGUAGES")
    @classmethod
    def check_languages(cls, value):
        return None if value is None else normalize_language_list(value)

    @field_validator("OUTPUT_FILE_MODE")
    @classmethod
    def check_file_mode(cls, value):
        return None if value is None else normalize_file_mode(value)

    @field_validator("DISTRIBUTED_PUBLIC_URL", "DISTRIBUTED_LEADER_URL")
    @classmethod
    def check_url(cls, value):
        return "" if value is None else normalize_url(value)

    @field_validator("DISTRIBUTED_PEERS")
    @classmethod
    def check_peers(cls, value):
        return "" if value is None else normalize_url_list(value)

    @field_validator("DISTRIBUTED_NODE_NAME")
    @classmethod
    def check_node_name(cls, value):
        if value is None:
            return None
        text = value.strip()
        if not text:
            raise ValueError("Node name requires a value")
        return text
