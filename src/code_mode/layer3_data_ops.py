"""
Layer 3: Data Operations

Process large datasets at edge without context bloat.
Filter, aggregate, transform, and sort data in the sandbox
before returning to the model.

Tools:
- filter_data_records: Filter records by field value
- aggregate_data_records: Group and aggregate records
- transform_data_records: Extract/map specific fields
- sort_data_records: Sort records with optional limit
"""
from typing import List, Dict, Any, Literal, Optional, Union
from collections import defaultdict
import statistics
import time
import logging

logger = logging.getLogger(__name__)


def filter_data_records(
    records: List[Dict[str, Any]],
    filter_column: str,
    filter_value: Any,
    operator: Literal["==", "!=", "<", "<=", ">", ">=", "in", "contains"] = "=="
) -> Dict[str, Any]:
    """
    Filter large datasets at the edge to reduce context consumption.
    Returns only matching records.
    
    Args:
        records: List of record dictionaries to filter
        filter_column: Field name to filter on
        filter_value: Value to compare against
        operator: Comparison operator (==, !=, <, <=, >, >=, in, contains)
        
    Returns:
        Dictionary with filtered data and statistics
        
    Example:
        # Filter tasks to only show completed ones
        filter_data_records(
            records=tasks,
            filter_column='status',
            filter_value='done',
            operator='=='
        )
        
        # Filter to high-priority items
        filter_data_records(
            records=issues,
            filter_column='priority',
            filter_value=1,
            operator='<='
        )
    """
    start_time = time.time()
    logger.info(f"Filtering {len(records)} records: {filter_column} {operator} {filter_value}")
    
    filtered = []
    
    for record in records:
        value = record.get(filter_column)
        
        try:
            if operator == "==":
                match = value == filter_value
            elif operator == "!=":
                match = value != filter_value
            elif operator == "<":
                match = value < filter_value
            elif operator == "<=":
                match = value <= filter_value
            elif operator == ">":
                match = value > filter_value
            elif operator == ">=":
                match = value >= filter_value
            elif operator == "in":
                match = value in filter_value if isinstance(filter_value, (list, tuple, set)) else False
            elif operator == "contains":
                match = str(filter_value).lower() in str(value).lower() if value else False
            else:
                match = False
                
            if match:
                filtered.append(record)
                
        except (TypeError, ValueError):
            # Skip records that can't be compared
            continue
    
    execution_time = time.time() - start_time
    
    return {
        "total_records": len(records),
        "filtered_count": len(filtered),
        "filter_applied": f"{filter_column} {operator} {filter_value}",
        "data": filtered,
        "execution_time": round(execution_time, 4)
    }


def aggregate_data_records(
    records: List[Dict[str, Any]],
    group_by: str,
    aggregate_field: str,
    aggregate_op: Literal["sum", "count", "avg", "min", "max", "median"] = "sum"
) -> Dict[str, Any]:
    """
    Aggregate records by field at the edge.
    Groups data and computes aggregations, returning only summary.
    
    Args:
        records: List of record dictionaries
        group_by: Field to group by
        aggregate_field: Field to aggregate
        aggregate_op: Operation (sum, count, avg, min, max, median)
        
    Returns:
        Dictionary with aggregated results by group
        
    Example:
        # Count tasks by status
        aggregate_data_records(
            records=tasks,
            group_by='status',
            aggregate_field='id',
            aggregate_op='count'
        )
        
        # Sum points by assignee
        aggregate_data_records(
            records=user_stories,
            group_by='assigned_to',
            aggregate_field='points',
            aggregate_op='sum'
        )
    """
    start_time = time.time()
    logger.info(f"Aggregating {len(records)} records: {aggregate_op}({aggregate_field}) by {group_by}")
    
    groups: Dict[Any, List] = defaultdict(list)
    
    for record in records:
        key = record.get(group_by, "null")
        value = record.get(aggregate_field)
        
        if value is not None:
            groups[key].append(value)
    
    results: Dict[str, Union[int, float, None]] = {}
    
    for key, values in groups.items():
        # Convert key to string for JSON serialization
        str_key = str(key) if key is not None else "null"
        
        # Filter to numeric values for numeric operations
        numeric_values = [v for v in values if isinstance(v, (int, float))]
        
        try:
            if aggregate_op == "sum":
                results[str_key] = sum(numeric_values) if numeric_values else 0
            elif aggregate_op == "count":
                results[str_key] = len(values)
            elif aggregate_op == "avg":
                results[str_key] = statistics.mean(numeric_values) if numeric_values else None
            elif aggregate_op == "min":
                results[str_key] = min(numeric_values) if numeric_values else None
            elif aggregate_op == "max":
                results[str_key] = max(numeric_values) if numeric_values else None
            elif aggregate_op == "median":
                results[str_key] = statistics.median(numeric_values) if numeric_values else None
            else:
                results[str_key] = None
        except (TypeError, ValueError, statistics.StatisticsError):
            results[str_key] = None
    
    execution_time = time.time() - start_time
    
    return {
        "total_records": len(records),
        "groups_count": len(results),
        "aggregation": f"{aggregate_op}({aggregate_field}) grouped by {group_by}",
        "results": results,
        "execution_time": round(execution_time, 4)
    }


def transform_data_records(
    records: List[Dict[str, Any]],
    field_mapping: Dict[str, str],
    include_null: bool = False
) -> Dict[str, Any]:
    """
    Transform records by extracting/mapping fields at the edge.
    Removes unnecessary data to reduce context.
    
    Args:
        records: List of record dictionaries
        field_mapping: Dictionary of output_field -> input_field
        include_null: Whether to include null values
        
    Returns:
        Dictionary with transformed records
        
    Example:
        # Extract just id, name, and status from tasks
        transform_data_records(
            records=tasks,
            field_mapping={
                'task_id': 'id',
                'task_name': 'subject',
                'task_status': 'status_name'
            }
        )
    """
    start_time = time.time()
    logger.info(f"Transforming {len(records)} records with mapping: {field_mapping}")
    
    transformed = []
    
    for record in records:
        new_record = {}
        
        for output_field, input_field in field_mapping.items():
            value = record.get(input_field)
            
            if value is not None or include_null:
                new_record[output_field] = value
        
        if new_record:  # Only add non-empty records
            transformed.append(new_record)
    
    execution_time = time.time() - start_time
    
    return {
        "total_records": len(records),
        "transformed_count": len(transformed),
        "fields_mapped": list(field_mapping.keys()),
        "data": transformed,
        "execution_time": round(execution_time, 4)
    }


def sort_data_records(
    records: List[Dict[str, Any]],
    sort_by: str,
    order: Literal["asc", "desc"] = "asc",
    limit: Optional[int] = None
) -> Dict[str, Any]:
    """
    Sort records by field at the edge.
    Optionally limit results for 'top N' queries.
    
    Args:
        records: List of record dictionaries
        sort_by: Field to sort by
        order: Sort order (asc or desc)
        limit: Optional limit for 'top N' queries
        
    Returns:
        Dictionary with sorted (and optionally limited) records
        
    Example:
        # Get top 10 highest priority issues
        sort_data_records(
            records=issues,
            sort_by='priority',
            order='asc',
            limit=10
        )
        
        # Get most recent user stories
        sort_data_records(
            records=stories,
            sort_by='created_date',
            order='desc',
            limit=5
        )
    """
    start_time = time.time()
    logger.info(f"Sorting {len(records)} records by {sort_by} {order}, limit={limit}")
    
    # Sort records
    def get_sort_key(record):
        value = record.get(sort_by)
        # Handle None values - put them at the end
        if value is None:
            return (1, "")  # Tuple to push None to end
        return (0, value)
    
    try:
        sorted_records = sorted(
            records, 
            key=get_sort_key,
            reverse=(order == "desc")
        )
    except TypeError:
        # If comparison fails, return unsorted
        sorted_records = records.copy()
    
    # Apply limit if specified
    if limit is not None and limit > 0:
        sorted_records = sorted_records[:limit]
    
    execution_time = time.time() - start_time
    
    return {
        "total_records": len(records),
        "returned_count": len(sorted_records),
        "sort_applied": f"{sort_by} {order}" + (f" LIMIT {limit}" if limit else ""),
        "data": sorted_records,
        "execution_time": round(execution_time, 4)
    }

