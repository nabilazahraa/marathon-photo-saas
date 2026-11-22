"""Copy to the Lambda asset root to satisfy P3-002's index.handler contract."""

from marathon_api.worker.lambda_handler import dead_letter_handler as dead_letter_handler
from marathon_api.worker.lambda_handler import handler as handler
