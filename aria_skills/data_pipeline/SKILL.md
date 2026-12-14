---
name: aria-datapipeline
description: "📊 Data pipeline management and ETL operations for Data Architect"
metadata: {"aria": {"emoji": "📊"}}
---

# aria-datapipeline

Data pipeline management and ETL. Define pipelines, validate data, infer schemas, transform data, and run quality checks.

## Usage

```tool
data_pipeline__<function>(<json_args>)
```

## Functions

### define_pipeline
Define a new data pipeline.

```tool
data_pipeline__define_pipeline({"name": "etl_daily", "steps": [{"type": "extract"}]})
```

### validate_data
Validate data against a schema.

```tool
data_pipeline__validate_data({"data": [...], "schema": {...}})
```

### infer_schema
Infer schema from data samples.

```tool
data_pipeline__infer_schema({"data": [...]})
```

### transform_data
Apply transformations to data.

```tool
data_pipeline__transform_data({"data": [...], "transformations": [...]})
```

### data_quality_check
Run data quality checks.

```tool
data_pipeline__data_quality_check({"data": [...]})
```
