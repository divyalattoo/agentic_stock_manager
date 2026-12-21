"""Field force: PJP adherence -- did each salesman actually work the beats his plan says?

Layer 2 (compute_pjp_adherence) is pure business logic, testable without a model.
Layer 3 (the pjp_adherence tool) is the adapter the agent calls.

"""

import json
from datetime import timedelta

from langchain.tools import tool

from distroiq.db import connect
from distroiq.tools.stock import latest_data_date