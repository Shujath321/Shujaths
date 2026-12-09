from typing import Dict, Any, List
import logging
import httpx
from app.config import settings

logger = logging.getLogger("geoserver_service")

TABLE_TO_LAYER_MAP = {
    "air cb": "air_cb",
    "breaker": "breaker",
    "switch": "switch",
    "load breaker switch": "load_break_switch",
    "load breaker Switch": "load_break_switch",
    "fuse": "fuse",
    "distribution transformer": "distribution_transformer",
    "distribution line": "distribution_line",
    "bus bar": "bus_bar",
    "bus coupler": "bus_coupler",
    "structure boundary": "structure_boundary",
    "pole": "pole",
}


class GeoServerService:
    def __init__(self):
        self.base_url = settings.GEOSERVER_URL.rstrip("/")
        self.workspace = settings.GEOSERVER_WORKSPACE
        self.wms_url = settings.GEOSERVER_WMS_URL
        self.auth = (settings.GEOSERVER_ADMIN_USER, settings.GEOSERVER_ADMIN_PASSWORD)

    def check_connection(self) -> Dict[str, Any]:
        """Check if GeoServer REST API is accessible."""
        try:
            with httpx.Client(timeout=3.0) as client:
                resp = client.get(
                    f"{self.base_url}/rest/about/version.json",
                    auth=self.auth,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    version_info = "Unknown"
                    try:
                        resources = data.get("about", {}).get("resource", [])
                        for res in resources:
                            if res.get("@name") == "GeoServer":
                                version_info = res.get("Version", "Unknown")
                                break
                    except Exception:
                        pass
                    return {
                        "status": "connected",
                        "url": self.base_url,
                        "workspace": self.workspace,
                        "version": version_info,
                        "message": "GeoServer is reachable and responding",
                    }
                else:
                    return {
                        "status": "disconnected",
                        "url": self.base_url,
                        "workspace": self.workspace,
                        "http_code": resp.status_code,
                        "message": f"GeoServer responded with HTTP {resp.status_code}",
                    }
        except Exception as e:
            return {
                "status": "disconnected",
                "url": self.base_url,
                "workspace": self.workspace,
                "error": str(e),
                "message": "GeoServer is unreachable",
            }

    def get_published_layers(self) -> List[Dict[str, Any]]:
        """Fetch all layers published under the configured workspace."""
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(
                    f"{self.base_url}/rest/workspaces/{self.workspace}/layers.json",
                    auth=self.auth,
                )
                if resp.status_code != 200:
                    logger.warning(f"Failed to fetch GeoServer layers: HTTP {resp.status_code}")
                    return []

                data = resp.json()
                raw_layers = data.get("layers", {}).get("layer", [])
                layers = []
                for lyr in raw_layers:
                    name = lyr.get("name")
                    layers.append(
                        {
                            "name": name,
                            "workspace": self.workspace,
                            "full_layer_name": f"{self.workspace}:{name}",
                            "wms_url": self.wms_url,
                            "wms_preview_url": (
                                f"{self.base_url}/{self.workspace}/wms"
                                f"?service=WMS&version=1.1.0&request=GetMap&layers={self.workspace}:{name}"
                                f"&styles=&bbox=79.52,17.97,79.55,18.00&width=768&height=400&srs=EPSG:4326&format=image%2Fpng"
                            ),
                            "rest_url": lyr.get("href"),
                        }
                    )
                return layers
        except Exception as e:
            logger.error(f"Error fetching GeoServer layers: {e}")
            return []

    def invalidate_layer_cache(self, table_or_layer_name: str) -> Dict[str, Any]:
        """
        Invalidate GeoWebCache (GWC) tile cache for a given table or layer.
        Ensures GeoServer tiles re-render immediately when switch/breaker state changes in DB.
        """
        key = table_or_layer_name.strip().lower()
        layer_name = TABLE_TO_LAYER_MAP.get(key, key.replace(" ", "_"))
        target_layer = f"{self.workspace}:{layer_name}"

        payload = f"<truncateLayer><layerName>{target_layer}</layerName></truncateLayer>"
        headers = {"Content-Type": "text/xml"}

        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.post(
                    f"{self.base_url}/gwc/rest/masstruncate",
                    content=payload,
                    headers=headers,
                    auth=self.auth,
                )
                if resp.status_code in (200, 204):
                    logger.info(f"Successfully truncated GWC cache for layer '{target_layer}'")
                    return {
                        "status": "success",
                        "layer": target_layer,
                        "invalidated": True,
                        "message": f"GeoWebCache cache truncated for '{target_layer}'",
                    }
                else:
                    logger.warning(f"GWC cache truncate for '{target_layer}' returned HTTP {resp.status_code}")
                    return {
                        "status": "warning",
                        "layer": target_layer,
                        "invalidated": False,
                        "http_code": resp.status_code,
                        "message": f"GWC cache truncate returned HTTP {resp.status_code}",
                    }
        except Exception as e:
            logger.error(f"Failed to invalidate GWC cache for '{target_layer}': {e}")
            return {
                "status": "error",
                "layer": target_layer,
                "invalidated": False,
                "error": str(e),
                "message": f"Failed to invalidate GWC cache: {str(e)}",
            }

    def get_gis_config(self) -> Dict[str, Any]:
        """Return GIS and GeoServer connection parameters for frontend map rendering."""
        return {
            "geoserver_url": self.base_url,
            "workspace": self.workspace,
            "wms_url": self.wms_url,
            "wfs_url": f"{self.base_url}/{self.workspace}/ows?service=WFS&version=1.0.0&request=GetFeature",
            "supported_layers": [
                "air_cb",
                "breaker",
                "bus_bar",
                "bus_coupler",
                "distribution_line",
                "distribution_transformer",
                "fuse",
                "load_break_switch",
                "pole",
                "structure_boundary",
                "switch",
            ],
            "default_srs": "EPSG:4326",
            "projection": "EPSG:3857",
        }


geoserver_service = GeoServerService()
