from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict, model_validator

Crop=Literal['wheat','barley','corn','sunflower','rapeseed','rice','cotton','alfalfa','pasture','fallow','other']
WorkKind=Literal['sowing','fertilizing','irrigation','spraying','scouting','harvesting','other']

class StrictModel(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)

class SeasonInput(StrictModel):
    year: int=Field(ge=1950,le=2100)
    crop: Crop
    variety: str=Field(default='',max_length=120)
    area_ha: Decimal=Field(gt=0,max_digits=12,decimal_places=3)
    sowing_date: date | None=None
    harvest_date: date | None=None
    harvest_t: Decimal | None=Field(default=None,ge=0,max_digits=14,decimal_places=3)
    notes: str=Field(default='',max_length=3000)

    @model_validator(mode='after')
    def dates(self):
        if self.sowing_date and self.harvest_date and self.harvest_date<self.sowing_date:
            raise ValueError('Harvest date cannot precede sowing date')
        for value in (self.sowing_date,self.harvest_date):
            if value and not self.year-1<=value.year<=self.year+1:
                raise ValueError('Dates must fall within one year of the season year')
        if self.harvest_t is not None and self.harvest_date is None:
            raise ValueError('Harvest quantity requires a harvest date')
        return self

class SeasonUpdate(SeasonInput):
    expected_revision: int=Field(ge=1)

class SeasonStatus(StrictModel):
    status: Literal['active','harvested','closed']
    expected_revision: int=Field(ge=1)

class WorkInput(StrictModel):
    kind: WorkKind
    title: str=Field(min_length=2,max_length=150)
    planned_date: date
    assignee_id: str | None=Field(default=None,max_length=36)
    cost_kzt: Decimal=Field(default=Decimal('0'),ge=0,max_digits=14,decimal_places=2)
    quantity: Decimal | None=Field(default=None,gt=0,max_digits=14,decimal_places=3)
    unit: Literal['kg','t','l','m3','ha','hours'] | None=None
    notes: str=Field(default='',max_length=3000)

    @model_validator(mode='after')
    def paired_quantity(self):
        if (self.quantity is None)!=(self.unit is None): raise ValueError('Quantity and unit must be supplied together')
        return self

class WorkUpdate(WorkInput):
    expected_revision: int=Field(ge=1)

class WorkStatus(StrictModel):
    status: Literal['in_progress','completed','cancelled']
    expected_revision: int=Field(ge=1)
    completed_on: date | None=None

    @model_validator(mode='after')
    def completion(self):
        if (self.status=='completed') != (self.completed_on is not None):
            raise ValueError('completed_on is required only for completed work')
        if self.completed_on and self.completed_on>date.today(): raise ValueError('Completion cannot be in the future')
        return self

class FieldAnalysis(StrictModel):
    layer_id: str=Field(max_length=36)
    index: Literal['NDVI','EVI','SAVI','NDWI']='NDVI'
    all_touched: bool=False
    low_threshold: float=Field(default=.2,ge=-1,le=1)
    anomaly_threshold: float=Field(default=.15,gt=0,le=1)
    baseline_id: str | None=Field(default=None,max_length=36)


class SeasonRead(SeasonInput):
    id: str
    code: str
    field_id: str
    status: Literal['planned','active','harvested','closed']
    yield_t_ha: float | None
    revision: int
    created_by: str
    created_at: datetime
    updated_at: datetime

class SeasonHistoryRead(SeasonRead):
    same_crop_as_previous_year: bool

class SeasonPage(BaseModel):
    items: list[SeasonHistoryRead]
    total: int
    offset: int
    limit: int

class WorkRead(WorkInput):
    id: str
    code: str
    season_id: str
    status: Literal['planned','in_progress','completed','cancelled']
    completed_on: date | None
    revision: int
    created_by: str
    created_at: datetime
    updated_at: datetime

class WorkPage(BaseModel):
    items: list[WorkRead]
    total: int
    offset: int
    limit: int
