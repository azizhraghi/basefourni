from connectors.base import BaseConnector, InteractiveConnector, EMPTY_RESULT_TEMPLATE
from connectors.infogreffe import InfogreffeConnector
from connectors.pappers import PappersConnector
from connectors.insee import INSEEConnector
from connectors.inpi import INPIConnector
from connectors.entreprises_gouv import EntreprisesGouvConnector
from connectors.data_gouv import DataGouvConnector

__all__ = [
    "BaseConnector",
    "InteractiveConnector",
    "EMPTY_RESULT_TEMPLATE",
    "InfogreffeConnector",
    "PappersConnector",
    "INSEEConnector",
    "INPIConnector",
    "EntreprisesGouvConnector",
    "DataGouvConnector",
]

# Ordre de priorité (conf Q10 client)
ALL_CONNECTORS_ORDERED = [
    ("Infogreffe",          InfogreffeConnector),
    ("Pappers",             PappersConnector),
    ("INSEE",               INSEEConnector),
    ("INPI",                INPIConnector),
    ("entreprises.gouv.fr", EntreprisesGouvConnector),
    ("data.gouv.fr",        DataGouvConnector),
]
