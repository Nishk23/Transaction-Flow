import os

from aws_lambda_powertools import Logger
from aws_lambda_powertools.metrics import MetricUnit, single_metric

logger = Logger(service=os.getenv("FLOW_SERVICE", "flow"))


def count(name: str, value: int = 1) -> None:
    with single_metric(
        name=name,
        unit=MetricUnit.Milliseconds
        if name == "ProcessingDuration"
        else MetricUnit.Count,
        value=value,
        namespace=os.getenv("POWERTOOLS_METRICS_NAMESPACE", "flow-dev"),
    ) as metric:
        metric.add_dimension(name="Application", value="flow")
