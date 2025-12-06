"""
Pydantic models for Data Operations (Layer 3)
"""
from typing import Optional, List, Dict, Any, Literal, Union
from pydantic import BaseModel, Field


# Filter Models
class FilterRequest(BaseModel):
    """Request model for filtering records."""
    records: List[Dict[str, Any]] = Field(..., description="Records to filter")
    filter_column: str = Field(..., description="Column/field name to filter on")
    filter_value: Any = Field(..., description="Value to compare against")
    operator: Literal["==", "!=", "<", "<=", ">", ">=", "in", "contains"] = Field(
        default="==",
        description="Comparison operator"
    )


class FilterResult(BaseModel):
    """Result model for filtering records."""
    total_records: int = Field(..., description="Total records before filtering")
    filtered_count: int = Field(..., description="Number of records after filtering")
    filter_applied: str = Field(..., description="Description of filter applied")
    data: List[Dict[str, Any]] = Field(..., description="Filtered records")
    execution_time: float = Field(default=0.0, description="Processing time in seconds")


# Aggregate Models
class AggregateRequest(BaseModel):
    """Request model for aggregating records."""
    records: List[Dict[str, Any]] = Field(..., description="Records to aggregate")
    group_by: str = Field(..., description="Field to group by")
    aggregate_field: str = Field(..., description="Field to aggregate")
    aggregate_op: Literal["sum", "count", "avg", "min", "max", "median"] = Field(
        default="sum",
        description="Aggregation operation"
    )


class AggregateResult(BaseModel):
    """Result model for aggregating records."""
    total_records: int = Field(..., description="Total records processed")
    groups_count: int = Field(..., description="Number of groups created")
    aggregation: str = Field(..., description="Description of aggregation performed")
    results: Dict[str, Union[int, float, None]] = Field(
        ..., 
        description="Aggregation results by group"
    )
    execution_time: float = Field(default=0.0, description="Processing time in seconds")


# Transform Models
class TransformRequest(BaseModel):
    """Request model for transforming records."""
    records: List[Dict[str, Any]] = Field(..., description="Records to transform")
    field_mapping: Dict[str, str] = Field(
        ..., 
        description="Mapping of output_field -> input_field"
    )
    include_null: bool = Field(
        default=False, 
        description="Whether to include null values"
    )


class TransformResult(BaseModel):
    """Result model for transforming records."""
    total_records: int = Field(..., description="Total records processed")
    transformed_count: int = Field(..., description="Number of records transformed")
    fields_mapped: List[str] = Field(..., description="Fields that were mapped")
    data: List[Dict[str, Any]] = Field(..., description="Transformed records")
    execution_time: float = Field(default=0.0, description="Processing time in seconds")


# Sort Models
class SortRequest(BaseModel):
    """Request model for sorting records."""
    records: List[Dict[str, Any]] = Field(..., description="Records to sort")
    sort_by: str = Field(..., description="Field to sort by")
    order: Literal["asc", "desc"] = Field(default="asc", description="Sort order")
    limit: Optional[int] = Field(
        default=None, 
        ge=1,
        description="Optional limit for 'top N' queries"
    )


class SortResult(BaseModel):
    """Result model for sorting records."""
    total_records: int = Field(..., description="Total records processed")
    returned_count: int = Field(..., description="Number of records returned")
    sort_applied: str = Field(..., description="Description of sort applied")
    data: List[Dict[str, Any]] = Field(..., description="Sorted records")
    execution_time: float = Field(default=0.0, description="Processing time in seconds")

