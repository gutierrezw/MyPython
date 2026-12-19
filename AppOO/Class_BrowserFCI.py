import asyncio
import os
import logging
import re

from datetime import date, datetime

os.environ.setdefault(
    "PLAYWRIGHT_BROWSERS_PATH",
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "ms-playwright"),
)

from Mysql_Finanzas import FinanceScreen
from Modulos_Utilitarios import read_json_tmp, write_json_tmp

_logger = logging.getLogger("BrowserFCI")

_TIMEOUT = 30_000
_MODAL_WAIT = 5_000
_BLOCKED_FILE = "browser_fci_blocked.json"


class BrowserFCI:

    def _check_blocked(self) -> bool:
        data = read_json_tmp(_BLOCKED_FILE)
        if data.get("blocked"):
            _logger.error(
                f"BrowserFCI bloqueado desde {data.get('timestamp')} — razón: {data.get('reason')}. "
                "Ejecutá BrowserFCI().reset_blocked() para liberar."
            )
            return True
        return False

    def _set_blocked(self, reason: str):
        write_json_tmp(
            _BLOCKED_FILE,
            {
                "blocked": True,
                "reason": reason,
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            },
        )
        _logger.error(f"BrowserFCI — BLOQUEADO: {reason}")

    def reset_blocked(self):
        write_json_tmp(_BLOCKED_FILE, {"blocked": False})
        _logger.warning("BrowserFCI — bloqueo liberado manualmente")

    # ── BBVA Argentina ────────────────────────────────────────────────────
    _BBVA_URL_LOGIN = "https://online.bbva.com.ar/fnetcore/login/index.html"
    _BBVA_BTN_LOGIN = "Ingresar"

    # ── Santander Argentina ───────────────────────────────────────────────
    _SANT_URL_LOGIN = "https://www2.personas.santander.com.ar/obp-webapp/angular/#!/login"
    _SANT_SEL_USER = "#datosusuario"
    _SANT_SEL_PASS = "#clave"
    _SANT_BTN_LOGIN = "Ingresar"
    _SANT_SEL_DL = '[data-testid="downloadLink"]'

    # ── Helpers async BBVA ────────────────────────────────────────────────

    async def _wait_nav(self, page):
        await page.wait_for_load_state("domcontentloaded", timeout=_TIMEOUT)
        await page.wait_for_timeout(1_500)

    async def _fill_shadow(self, page, aria_label: str, value: str) -> bool:
        """Llena un input dentro de shadow DOM anidado buscando por aria-label."""
        return await page.evaluate(
            """([label, val]) => {
                function findInput(root) {
                    for (const el of root.querySelectorAll('input')) {
                        if (el.getAttribute('aria-label') === label) return el;
                    }
                    for (const el of root.querySelectorAll('*')) {
                        if (el.shadowRoot) {
                            const found = findInput(el.shadowRoot);
                            if (found) return found;
                        }
                    }
                    return null;
                }
                const input = findInput(document);
                if (!input) return false;
                const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
                setter.call(input, val);
                input.dispatchEvent(new Event('input', {bubbles: true}));
                input.dispatchEvent(new Event('change', {bubbles: true}));
                return true;
            }""",
            [aria_label, value],
        )

    async def _bbva_login(self, page, nro_doc: str, usuario: str, clave: str):
        """Login BBVA. Con perfil limpio llena DNI+usuario+clave vía JS (shadow DOM anidado).
        Con sesión activa solo aparece el campo clave."""
        await page.goto(self._BBVA_URL_LOGIN, wait_until="domcontentloaded", timeout=_TIMEOUT)
        await page.wait_for_timeout(3_000)  # esperar render de web components

        # Detectar si es sesión nueva (aparece campo DNI) o sesión activa (solo clave)
        tiene_doc = await self._fill_shadow(page, "Número de documento", nro_doc or "")
        if tiene_doc:
            await self._fill_shadow(page, "Usuario", usuario)
            # Tildar "Recordar mi documento y usuario"
            try:
                chk = page.get_by_label("Recordar mi documento y usuario")
                if not await chk.is_checked():
                    await chk.check()
            except Exception:
                pass
            await page.wait_for_timeout(500)

        await self._fill_shadow(page, "Clave", clave)
        await page.wait_for_timeout(1_000)

        btn_login = page.get_by_role("button", name=self._BBVA_BTN_LOGIN)
        try:
            await btn_login.wait_for(state="enabled", timeout=10_000)
        except Exception:
            pass  # si no se habilitó solo, forzar click igual
        await btn_login.click(force=True)
        await self._wait_nav(page)

        await self._bbva_dismiss_modals(page)

    async def _bbva_dismiss_modals(self, page):
        """Cierra cualquier modal/banner promocional de BBVA."""
        for nombre in ("No me interesa", "Cerrar", "No, gracias"):
            for role in ("button", "link"):
                try:
                    btn = page.get_by_role(role, name=nombre)
                    await btn.wait_for(state="visible", timeout=_MODAL_WAIT)
                    await btn.click()
                    await page.wait_for_timeout(800)
                    break
                except Exception:
                    pass

    async def _bbva_navegar_movimientos(self, page):
        """Desde el dashboard navega hasta la pantalla Movimientos de FCI."""
        await self._bbva_dismiss_modals(page)
        card = page.get_by_role("button", name="Estás en la inversión 1 de 1")
        await card.wait_for(state="visible", timeout=_TIMEOUT)
        await card.click()
        await self._wait_nav(page)
        btn_mov = page.get_by_role("button", name="Mostrar movimientos")
        await btn_mov.nth(1).click()
        await page.wait_for_function("() => window.location.hash.includes('movements')", timeout=_TIMEOUT)
        await page.wait_for_timeout(2_000)
        btn_dl = page.locator("button", has_text=re.compile(r"^[\s]*Descargar$")).first
        await btn_dl.wait_for(state="visible", timeout=_TIMEOUT)

    async def _bbva_async(
        self, profile_dir: str, nro_doc: str, usuario: str, clave: str, destino: str, prefijo: str
    ) -> str | None:
        from playwright.async_api import async_playwright, TimeoutError as AsyncTimeout

        try:
            async with async_playwright() as pw:
                ctx = await pw.chromium.launch_persistent_context(
                    profile_dir,
                    headless=False,
                    accept_downloads=True,
                    permissions=["geolocation"],
                    geolocation={"latitude": -34.6037, "longitude": -58.3816},
                    args=["--disable-blink-features=AutomationControlled"],
                )
                page = await ctx.new_page()
                await self._bbva_login(page, nro_doc, usuario, clave)
                await self._bbva_navegar_movimientos(page)
                nombre = f"{prefijo}{date.today().strftime('%Y%m%d')}.xls"
                ruta = os.path.join(destino, nombre)
                async with page.expect_download(timeout=_TIMEOUT) as dl_info:
                    await page.locator("button", has_text=re.compile(r"^[\s]*Descargar$")).first.click()
                download = await dl_info.value
                await download.save_as(ruta)
                await ctx.close()
                _logger.warning(f"download_bbva: guardado en {ruta}")
                return ruta
        except AsyncTimeout as e:
            self._set_blocked(f"BBVA timeout: {e}")
        except Exception as e:
            self._set_blocked(f"BBVA: {e}")
        return None

    # ── Métodos públicos ──────────────────────────────────────────────────

    def download_bbva(self, desde: date, destino: str, prefijo: str) -> str | None:
        """Descarga el Excel de movimientos FCI desde BBVA Argentina."""
        if self._check_blocked():
            return None
        creds = FinanceScreen().get_bank_credentials("BBVA")
        if not creds:
            _logger.error("download_bbva: credenciales BBVA no configuradas en fin_banks")
            return None

        clave = creds["login_pass"]
        raw = creds["login_user"] or ""
        nro_doc, usuario = raw.split("|", 1) if "|" in raw else ("", raw)

        profile_dir = os.path.join(os.environ.get("APPOO_TMP", "tmp"), "bbva_profile")
        os.makedirs(profile_dir, exist_ok=True)

        return asyncio.run(self._bbva_async(profile_dir, nro_doc, usuario, clave, destino, prefijo))

    async def _sant_login(self, page, usuario: str, clave: str):
        """Login Santander escribiendo las credenciales de fin_banks — no depende del autofill de Chrome."""
        await page.goto(self._SANT_URL_LOGIN, wait_until="domcontentloaded", timeout=_TIMEOUT)

        await page.locator(self._SANT_SEL_USER).wait_for(state="visible", timeout=_TIMEOUT)
        await page.locator(self._SANT_SEL_USER).fill(usuario)
        await page.locator(self._SANT_SEL_PASS).fill(clave)

        await page.locator("button.button-login").click()
        await self._wait_nav(page)

    async def _frame_visible(self, page, selector: str):
        """Locator visible de `selector` en el primer frame que lo tenga — Santander anida la app de fondos."""
        for _ in range(int(_TIMEOUT / 500)):
            for frame in page.frames:
                loc = frame.locator(f"{selector} >> visible=true").first
                if await loc.count():
                    return loc
            await page.wait_for_timeout(500)

        nodos = sum([await f.locator(selector).count() for f in page.frames])
        raise RuntimeError(f"'{selector}' no visible: frames={len(page.frames)}, nodos={nodos}")

    async def _sant_navegar_descarga(self, page):
        """Dashboard → Superfondos → tab Operaciones → devuelve el botón Descargar."""
        acceso = page.get_by_text("Superfondos", exact=True).first
        await acceso.wait_for(state="visible", timeout=_TIMEOUT)
        await acceso.click()
        await self._wait_nav(page)

        operaciones = await self._frame_visible(page, "text='Operaciones'")
        await operaciones.click()
        await self._wait_nav(page)

        return await self._frame_visible(page, self._SANT_SEL_DL)

    async def _sant_async(
        self, profile_dir: str, usuario: str, clave: str, desde: date, destino: str, prefijo: str
    ) -> str | None:
        from playwright.async_api import async_playwright, TimeoutError as AsyncTimeout

        try:
            async with async_playwright() as pw:
                ctx = await pw.chromium.launch_persistent_context(
                    profile_dir,
                    headless=False,
                    accept_downloads=True,
                    args=["--disable-blink-features=AutomationControlled"],
                )
                page = await ctx.new_page()
                try:
                    await self._sant_login(page, usuario, clave)
                    descarga = await self._sant_navegar_descarga(page)
                    async with page.expect_download(timeout=_TIMEOUT) as dl_info:
                        await descarga.click()
                    download = await dl_info.value
                except Exception:
                    # captura con el navegador vivo: fuera del async with la pagina ya esta cerrada
                    shot = os.path.join(os.environ.get("APPOO_TMP", "tmp"), "sant_timeout.png")
                    try:
                        await page.screenshot(path=shot, full_page=True)
                        _logger.error(f"Santander falla en {page.url} - screenshot: {shot}")
                    except Exception as shot_err:
                        _logger.error(f"Santander: screenshot fallido: {shot_err}")
                    raise
                nombre = download.suggested_filename or f"{prefijo}{date.today().strftime('%Y-%m-%d')}.xlsx"
                ruta = os.path.join(destino, nombre)
                await download.save_as(ruta)
                await ctx.close()
                _logger.warning(f"download_santander: guardado en {ruta}")
                return ruta
        except AsyncTimeout as e:
            self._set_blocked(f"Santander timeout: {e}")
        except Exception as e:
            _logger.error(f"Santander: {type(e).__name__}: {e}")
            self._set_blocked(f"Santander: {e}")
        return None

    def download_santander(self, desde: date, destino: str, prefijo: str) -> str | None:
        """Descarga el Excel de movimientos FCI desde Santander Argentina."""
        if self._check_blocked():
            return None
        creds = FinanceScreen().get_bank_credentials("Santander")
        if not creds:
            _logger.error("download_santander: credenciales Santander no configuradas en fin_banks")
            return None

        usuario = creds["login_user"]
        clave = creds["login_pass"]

        profile_dir = os.path.join(os.environ.get("APPOO_TMP", "tmp"), "santander_profile")
        os.makedirs(profile_dir, exist_ok=True)

        return asyncio.run(self._sant_async(profile_dir, usuario, clave, desde, destino, prefijo))
