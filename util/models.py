"""SQLAlchemy models representing the current recorder database schema."""

from sqlalchemy import ForeignKey, Integer, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Provider(Base):
    __tablename__ = "providers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text)
    program: Mapped[str] = mapped_column(Text, default="")
    language: Mapped[str] = mapped_column(Text, default="python")
    script: Mapped[str] = mapped_column(Text, default="")
    values_json: Mapped[str] = mapped_column(Text, default="{}")
    env_file: Mapped[str] = mapped_column(Text, default="")


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    quality: Mapped[str] = mapped_column(Text)
    proxy: Mapped[str] = mapped_column(Text, default="")
    provider_id: Mapped[int | None] = mapped_column(ForeignKey("providers.id"), nullable=True)
    enabled: Mapped[int] = mapped_column(Integer, default=1)
    encoder: Mapped[str] = mapped_column(Text)
    options: Mapped[str] = mapped_column(Text)
    device: Mapped[str] = mapped_column(Text, default="")
    keep_ts: Mapped[int] = mapped_column(Integer, default=0)


class Conversion(Base):
    __tablename__ = "conversions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    name: Mapped[str] = mapped_column(Text)
    path: Mapped[str] = mapped_column(Text, unique=True)
    encoder: Mapped[str] = mapped_column(Text)
    options: Mapped[str] = mapped_column(Text)
    device: Mapped[str] = mapped_column(Text, default="")
    keep_ts: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(Text, default="queued")
    message: Mapped[str] = mapped_column(Text, default="")
    progress: Mapped[float] = mapped_column(default=0)
    source_size: Mapped[int] = mapped_column(Integer, default=0)
    output_size: Mapped[int] = mapped_column(Integer, default=0)
    created: Mapped[int] = mapped_column(Integer)


class Recording(Base):
    __tablename__ = "recordings"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    started: Mapped[int] = mapped_column(Integer)
    summary: Mapped[str] = mapped_column(Text)


class Favicon(Base):
    __tablename__ = "favicons"

    domain: Mapped[str] = mapped_column(Text, primary_key=True)
    image: Mapped[bytes]
    mime: Mapped[str] = mapped_column(Text)
    expires: Mapped[int] = mapped_column(Integer)


class WorkerStatus(Base):
    __tablename__ = "worker_status"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    updated: Mapped[int] = mapped_column(Integer)
    version: Mapped[str] = mapped_column(Text)
    statuses: Mapped[str] = mapped_column(Text)
