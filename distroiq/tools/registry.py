"""The one list of tools every DistroIQ agent uses.

Add a new tool here once; ask.py, loop.py and graph.py all import ALL_TOOLS.
"""

from distroiq.tools.field import pjp_adherence
from distroiq.tools.fill import fill_rate
from distroiq.tools.gaps import distribution_gaps
from distroiq.tools.sales import sales_performance
from distroiq.tools.stock import stock_health

ALL_TOOLS = [stock_health, sales_performance, pjp_adherence, fill_rate, distribution_gaps]