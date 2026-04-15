"""
Cliente de Garmin Connect con manejo automático de autenticación y tokens.

Flujo de autenticación:
1. Primera ejecución: login completo con email/password → guarda tokens
2. Ejecuciones siguientes: carga tokens desde archivo, refresca automáticamente
3. En error de auth: re-autenticación y reintento
"""
import time
from pathlib import Path
from typing import Optional

from utils.logger import setup_logger

logger = setup_logger("garmin_client")

# Ruta por defecto (local). En Railway se sobreescribe con GARMIN_TOKEN_STORE=/app/data/garmin_tokens
_DEFAULT_TOKEN_STORE = Path.home() / ".garminconnect"


class GarminClient:
    def __init__(self, email: str, password: str, token_store: Path = _DEFAULT_TOKEN_STORE):
        self.email = email
        self.password = password
        self.token_store = token_store
        self._client = None

    def _authenticate(self):
        """Autentica con Garmin Connect y retorna el cliente."""
        try:
            from garminconnect import Garmin, GarminConnectAuthenticationError
        except ImportError:
            raise ImportError(
                "Instala la dependencia: pip install garminconnect"
            )

        client = Garmin(self.email, self.password)
        self.token_store.mkdir(mode=0o700, parents=True, exist_ok=True)
        token_file = self.token_store / "garmin_tokens.json"

        try:
            client.login(str(self.token_store))
            logger.info("Sesión Garmin restaurada desde tokens guardados")
        except FileNotFoundError:
            logger.info("Primera autenticación con Garmin Connect...")
            client.login()
            try:
                client.garth.dump(str(self.token_store))
                token_file.chmod(0o600)
                logger.info(f"Tokens guardados en {TOKEN_STORE}")
            except Exception as e:
                logger.warning(f"No se pudieron guardar los tokens: {e}")
        except Exception:
            logger.info("Tokens expirados, re-autenticando...")
            client.login()
            try:
                client.garth.dump(str(self.token_store))
            except Exception as e:
                logger.warning(f"No se pudieron guardar los tokens renovados: {e}")

        return client

    def _get_client(self):
        """Retorna el cliente autenticado, inicializando si es necesario."""
        if self._client is None:
            self._client = self._authenticate()
        return self._client

    def test_connection(self) -> None:
        """Verifica que la conexión con Garmin funcione. Lanza excepción si falla."""
        try:
            client = self._get_client()
            profile = client.get_full_name()
            logger.info(f"Conexión con Garmin OK. Usuario: {profile}")
        except Exception as e:
            raise ConnectionError(f"No se pudo conectar a Garmin Connect: {e}")

    def get_recent_activities(self, limit: int = 10) -> list:
        """
        Obtiene las actividades más recientes.
        Reintenta una vez si hay error de autenticación.
        """
        try:
            from garminconnect import GarminConnectAuthenticationError, GarminConnectTooManyRequestsError
        except ImportError:
            raise ImportError("Instala la dependencia: pip install garminconnect")

        for attempt in range(2):
            try:
                client = self._get_client()
                activities = client.get_activities(0, limit)
                logger.debug(f"Obtenidas {len(activities)} actividades de Garmin")
                return activities
            except GarminConnectAuthenticationError:
                if attempt == 0:
                    logger.warning("Error de autenticación, re-autenticando...")
                    self._client = None
                else:
                    raise
            except GarminConnectTooManyRequestsError:
                logger.warning("Garmin: demasiadas solicitudes, esperando 5 minutos...")
                raise
            except Exception as e:
                if attempt == 0:
                    logger.warning(f"Error obteniendo actividades (intento {attempt+1}): {e}")
                    time.sleep(2)
                else:
                    raise

        return []

    def get_activity_details(self, activity_id: str) -> Optional[dict]:
        """Obtiene detalles completos de una actividad específica."""
        try:
            client = self._get_client()
            return client.get_activity_details(activity_id)
        except Exception as e:
            logger.warning(f"No se pudieron obtener detalles de actividad {activity_id}: {e}")
            return None

    def get_heart_rate_zones(self, activity_id: str) -> Optional[dict]:
        """Obtiene la distribución de zonas de frecuencia cardíaca de una actividad."""
        try:
            client = self._get_client()
            return client.get_activity_hr_in_timezones(activity_id)
        except Exception as e:
            logger.debug(f"No se pudo obtener zonas FC para actividad {activity_id}: {e}")
            return None
