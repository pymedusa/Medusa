"""Stable API response schemas used by the generated TypeScript client."""
from pydantic import BaseModel


class EpisodeStatistics(BaseModel):
    downloaded: int
    snatched: int
    total: int


class ShowStatistics(BaseModel):
    active: int
    total: int


class OverallStatistics(BaseModel):
    episodes: EpisodeStatistics
    shows: ShowStatistics
