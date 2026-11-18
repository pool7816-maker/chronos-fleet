"""Private ASGI transport. Factory/import does not open DB, ports or network.

Only a localhost Tailscale Serve proxy supplies the configured owner's identity.
Financial writes additionally need exact Origin, JSON and a custom confirmation
header. No CORS, cookies, external AI, collector or scheduler is installed here.
"""
from dataclasses import dataclass
import asyncio
import ipaddress
import json
from urllib.parse import urlsplit

from platform_api_core import APIError

SECURITY_HEADERS = {"Cache-Control":"no-store", "X-Content-Type-Options":"nosniff",
    "Referrer-Policy":"no-referrer", "Content-Security-Policy":"default-src 'none'; frame-ancestors 'none'"}


@dataclass(frozen=True)
class AccessPolicy:
    owner_login: str
    public_origin: str

    def __post_init__(self):
        url = urlsplit(self.public_origin)
        if (url.scheme != "https" or not url.hostname or url.username or url.password
                or url.path or url.query or url.fragment or url.port not in (None,443)
                or self.public_origin != "https://" + url.netloc or not self.owner_login
                or self.owner_login != self.owner_login.strip() or len(self.owner_login)>254):
            raise ValueError("본인 로그인과 정확한 HTTPS origin을 명시하세요.")


def create_app(access=None, *, writes_enabled=False, web_directory=None, backup_gate=None, runtime_identity=None):
    from starlette.applications import Starlette
    from starlette.concurrency import run_in_threadpool
    from starlette.requests import Request
    from starlette.responses import JSONResponse
    from starlette.routing import Route
    from starlette.responses import FileResponse
    import platform_api_core as core

    def response(value, status=200):
        return JSONResponse(value,status_code=status,headers=SECURITY_HEADERS)

    def authorize(request, *, write=False, preview=False):
        if not isinstance(access, AccessPolicy):
            raise APIError("ACCESS_NOT_CONFIGURED","본인 접속 설정이 필요합니다.",503)
        try:
            local = request.client is not None and ipaddress.ip_address(request.client.host).is_loopback
        except ValueError:
            local = False
        def single(name):
            values = request.headers.getlist(name)
            return values[0] if len(values)==1 else None
        if (not local or single("tailscale-user-login") != access.owner_login
                or single("host") != urlsplit(access.public_origin).netloc):
            raise APIError("UNAUTHORIZED","본인 접속 권한을 확인하세요.",401)
        if write:
            if writes_enabled is not True and not preview:
                raise APIError("WRITES_DISABLED","운영 기록 API는 아직 활성화되지 않았습니다.",403)
            if (single("origin") != access.public_origin
                    or single("x-chronos-confirm") != "record"
                    or single("content-type") != "application/json"):
                raise APIError("WRITE_ORIGIN_REQUIRED","같은 앱에서 기록 내용을 확인한 요청이 필요합니다.",403)
        return access.owner_login

    async def health(request):
        from record_admission import state
        admission = (await run_in_threadpool(backup_gate.status) if writes_enabled is True and backup_gate is not None
                     else state("NOT_CONFIGURED" if writes_enabled is True else "DISABLED"))
        return response({"service":"chronos.platform.api.v1","writes_enabled":writes_enabled is True,
            "runtime":runtime_identity,
            "database_verified":False,"write_admission":admission})

    async def operations(request):
        from server_monitor import read_status
        from server_notifications import read_status as notification_status
        value = await run_in_threadpool(read_status)
        return response({**value, 'notifications': await run_in_threadpool(notification_status)})

    async def briefing(request):
        from broker_current_portfolio import load_current_portfolio
        from broker_refresh import read_refresh_marker
        marker = await run_in_threadpool(read_refresh_marker, include_ledger=True)
        value = await run_in_threadpool(core.read_briefing)
        broker_portfolio = await run_in_threadpool(load_current_portfolio)
        return response({**value, "broker_current_portfolio": broker_portfolio, "broker_refresh": marker})

    async def broker_refresh(request):
        from broker_refresh import read_refresh_marker
        marker = await run_in_threadpool(read_refresh_marker, include_ledger=True)
        if marker["status"] == "UNAVAILABLE":
            raise APIError("BROKER_REFRESH_UNAVAILABLE", "증권사 수집 상태를 확인하지 못했습니다.", 503)
        return response(marker)

    async def broker_trade_reviews(request):
        from platform_broker_trades import list_api_reviews
        return response(await run_in_threadpool(list_api_reviews))

    async def toss_trade_reviews(request):
        from platform_broker_toss_trades import list_reviews
        return response(await run_in_threadpool(list_reviews))

    async def broker_fx_reviews(request):
        from platform_broker_fx import list_reviews
        return response(await run_in_threadpool(list_reviews))

    async def broker_fx_ledger(request):
        from platform_broker_fx import read_journal
        try:
            return response(await run_in_threadpool(read_journal))
        except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
            raise APIError('BROKER_FX_JOURNAL_UNAVAILABLE','환전 정산 원장의 확인서를 대조하지 못했습니다.',503) from None

    async def broker_sync_status(request):
        from broker_sync_status import load
        try:
            return response(await run_in_threadpool(load))
        except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
            raise APIError("BROKER_SYNC_UNAVAILABLE", "증권사 동기화 범위를 확인하지 못했습니다.", 503) from None

    async def broker_activity(request):
        from ui.broker_activity_panel import load_broker_activity, select_activity

        try:
            activity = await run_in_threadpool(load_broker_activity)
            if activity is None:
                return response({"rows": [], "matched_count": 0, "through": None,
                                 "published_at": None, "current": False})
            try:
                return response(select_activity(activity, query(request)))
            except ValueError:
                raise APIError("INVALID_QUERY", "증권사·유형·날짜·페이지 선택을 확인하세요.", 422) from None
        except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
            raise APIError("BROKER_ACTIVITY_UNAVAILABLE", "증권사 거래 자료를 확인하지 못했습니다.", 503) from None

    async def receipt(request):
        return response(await run_in_threadpool(core.get_receipt,access.owner_login,request.path_params["request_id"]))

    async def command_effect(request):
        from platform_commands import get_effect
        return response(await run_in_threadpool(get_effect,access.owner_login,request.path_params["request_id"]))

    async def retry_status(request):
        from platform_effects import get_retry
        return response(await run_in_threadpool(get_retry, access.owner_login, request.path_params['request_id'], request.path_params['retry_id']))

    def query(request):
        value = dict(request.query_params)
        if len(value) != len(request.query_params.multi_items()):
            raise APIError("INVALID_QUERY", "중복 조회 조건을 확인하세요.", 422)
        return value

    async def management_target(request):
        from platform_portfolio_commands import read_target
        value = query(request)
        if "trade_id" in value:
            if not value["trade_id"].isdecimal():
                raise APIError("INVALID_QUERY", "거래를 선택하세요.", 422)
            value["trade_id"] = int(value["trade_id"])
        try:
            return response(await run_in_threadpool(read_target, value))
        except (ValueError, TypeError) as exc:
            raise APIError("INVALID_QUERY", str(exc), 422) from exc

    async def period_history(request):
        from platform_period_commands import history
        try:
            return response(await run_in_threadpool(history, access.owner_login, query(request)))
        except (ValueError, TypeError) as exc:
            raise APIError("INVALID_QUERY", str(exc), 422) from exc

    async def period_history_entry(request):
        from platform_period_commands import history_entry
        try:
            return response(await run_in_threadpool(history_entry, access.owner_login, query(request)))
        except (ValueError, TypeError) as exc:
            raise APIError("INVALID_QUERY", str(exc), 422) from exc

    async def external_archive(request):
        from platform_external_commands import listing, detail
        try:
            handler = detail if request.url.path.endswith("external-entry") else listing
            return response(await run_in_threadpool(handler, access.owner_login, query(request)))
        except (ValueError, TypeError) as exc:
            raise APIError("INVALID_QUERY", str(exc), 422) from exc

    async def management_trades(request):
        from platform_portfolio_commands import list_trades
        return response(await run_in_threadpool(list_trades, query(request)))

    async def management_decisions(request):
        from platform_decision_commands import list_records
        return response(await run_in_threadpool(list_records, query(request)))

    async def decision_trades(request):
        from platform_decision_commands import list_records
        return response(await run_in_threadpool(list_records, query(request), trades=True))

    async def management_ammo(request):
        from platform_ammo_commands import read_ammo
        return response(await run_in_threadpool(read_ammo, query(request)))

    async def performance(request):
        from platform_ui_data import read_performance
        query=dict(request.query_params)
        if len(request.query_params.multi_items())!=len(query):
            raise APIError("INVALID_PERIOD","중복 기간 선택을 확인하세요.",422)
        return response(await run_in_threadpool(read_performance,query))

    async def web_file(request):
        from pathlib import Path
        directory=Path(web_directory) if web_directory is not None else Path(__file__).resolve().parent/"web"/"dist"
        name=request.path_params.get("file_path") or "index.html"
        root=directory.resolve()
        path=(root/name).resolve()
        if not path.is_relative_to(root) or not path.is_file() or path.suffix not in (".html",".js",".css",".svg",".png",".webmanifest"):
            raise APIError("WEB_NOT_FOUND","화면 파일을 준비하거나 앱 주소를 확인하세요.",404)
        media={".webmanifest":"application/manifest+json",".js":"text/javascript",".css":"text/css",
               ".svg":"image/svg+xml",".html":"text/html",".png":"image/png"}
        return FileResponse(path,media_type=media[path.suffix])

    async def read_json(request, stream_limit=65536):
        try:
            async with asyncio.timeout(10):
                raw = bytearray()
                async for chunk in request.stream():
                    raw.extend(chunk)
                    if len(raw)>stream_limit:
                        raise APIError("REQUEST_TOO_LARGE","기록 요청 크기를 줄이세요.",413)
            def pairs(items):
                result = {}
                for key,value in items:
                    if key in result:
                        raise ValueError("duplicate JSON field")
                    result[key]=value
                return result
            def constant(_):
                raise ValueError("non-finite JSON number")
            body = json.loads(raw.decode("utf-8"),object_pairs_hook=pairs,parse_constant=constant)
            if len(raw) > 65536 and (not isinstance(body, dict) or body.get("command") != "EXTERNAL_TEXT_ARCHIVE"):
                raise APIError("REQUEST_TOO_LARGE", "일반 기록 요청의 크기를 줄이세요.", 413)
        except TimeoutError:
            raise APIError("REQUEST_TIMEOUT","입력 수신이 지연되었습니다. 같은 요청 ID로 확인하세요.",408)
        except (ValueError,UnicodeError,RecursionError):
            raise APIError("INVALID_JSON","기록 입력 형식을 확인하세요.",422)
        return body

    async def manual_source_preview(request):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from manual_source_review import review_excerpt
        body = await read_json(request)
        try:
            value = await run_in_threadpool(review_excerpt, body, as_of=datetime.now(ZoneInfo("Asia/Seoul")).date())
        except ValueError as exc:
            raise APIError("INVALID_SOURCE_EXCERPT", str(exc), 422) from exc
        return response(value)

    async def save(request, *, command=False, preview=False, derived=False):
        from platform_external_commands import MAX_REQUEST_BYTES
        body = await read_json(request, MAX_REQUEST_BYTES if command or preview else 65536)
        if preview:
            from platform_portfolio_commands import preview as prepare_preview
            return response(await run_in_threadpool(prepare_preview, body))
        from record_admission import deny_new_record
        guard = backup_gate.require_ready if backup_gate is not None else deny_new_record
        if derived:
            from platform_effects import retry
            return response(await run_in_threadpool(retry, access.owner_login, request.path_params['request_id'], body,
                            writes_enabled=writes_enabled, new_record_guard=guard))
        from platform_commands import execute
        return response(await run_in_threadpool(execute if command else core.record,access.owner_login,body,
                        writes_enabled=writes_enabled,new_record_guard=guard))

    async def save_command(request):
        return await save(request, command=True)

    async def command_preview(request):
        return await save(request, preview=True)

    async def record_preview(request):
        return response(await run_in_threadpool(core.preview_record, await read_json(request)))

    async def retry_effect(request):
        return await save(request, derived=True)

    async def known_error(request, exc):
        return response({"code":exc.code,"message":str(exc)},exc.status)

    async def unexpected_error(request, exc):
        return response({"code":"SERVICE_UNAVAILABLE","message":"저장 여부는 요청 ID로 확인하고 자료를 새로 조회하세요."},503)

    app = Starlette(debug=False,routes=[Route("/api/v1/health",health,methods=["GET"]),
        Route("/api/v1/operations",operations,methods=["GET"]),
        Route("/api/v1/briefing",briefing,methods=["GET"]),
        Route("/api/v1/broker-activity",broker_activity,methods=["GET"]),
        Route("/api/v1/broker-refresh",broker_refresh,methods=["GET"]),
        Route("/api/v1/broker-trade-reviews",broker_trade_reviews,methods=["GET"]),
        Route("/api/v1/broker-toss-trade-reviews",toss_trade_reviews,methods=["GET"]),
        Route('/api/v1/broker-fx-reviews',broker_fx_reviews,methods=['GET']),
        Route('/api/v1/broker-fx-ledger',broker_fx_ledger,methods=['GET']),
        Route("/api/v1/broker-sync-status",broker_sync_status,methods=["GET"]),
        Route("/api/v1/performance",performance,methods=["GET"]),
        Route("/api/v1/receipts/{request_id}",receipt,methods=["GET"]),
        Route("/api/v1/receipts/{request_id}/effects",command_effect,methods=["GET"]),
        Route("/api/v1/receipts/{request_id}/effects/retry",retry_effect,methods=["POST"]),
        Route("/api/v1/receipts/{request_id}/effects/retries/{retry_id}",retry_status,methods=["GET"]),
        Route("/api/v1/records",save,methods=["POST"]),
        Route("/api/v1/commands",save_command,methods=["POST"]),
        Route("/api/v1/command-preview",command_preview,methods=["POST"]),
        Route("/api/v1/record-preview",record_preview,methods=["POST"]),
        Route("/api/v1/manual-source-preview",manual_source_preview,methods=["POST"]),
        Route("/api/v1/manage/target",management_target,methods=["GET"]),
        Route("/api/v1/manage/period-history",period_history,methods=["GET"]),
        Route("/api/v1/manage/period-history-entry",period_history_entry,methods=["GET"]),
        Route("/api/v1/manage/external-archive",external_archive,methods=["GET"]),
        Route("/api/v1/manage/external-entry",external_archive,methods=["GET"]),
        Route("/api/v1/manage/trades",management_trades,methods=["GET"]),
        Route("/api/v1/manage/decisions",management_decisions,methods=["GET"]),
        Route("/api/v1/manage/decision-trades",decision_trades,methods=["GET"]),
        Route("/api/v1/manage/ammo",management_ammo,methods=["GET"]),
        Route("/app/",web_file,methods=["GET"]),Route("/app/{file_path:path}",web_file,methods=["GET"])],
        exception_handlers={APIError:known_error,Exception:unexpected_error})

    async def guarded(scope,receive,send):
        if scope["type"] == "lifespan":
            await app(scope,receive,send)
            return
        if scope["type"] != "http":
            if scope["type"] == "websocket":
                await send({"type":"websocket.close","code":1008})
            return
        request = Request(scope,receive)
        started = False
        try:
            authorize(request,write=request.method not in ("GET","HEAD","OPTIONS"),
                      preview=request.method == "POST" and scope.get("path") in
                      {"/api/v1/command-preview", "/api/v1/record-preview", "/api/v1/manual-source-preview"})
            # All response paths, including router 404/405, prohibit private-data caching.
            async def secure_send(message):
                nonlocal started
                if message["type"]=="http.response.start":
                    started = True
                    headers = [(k,v) for k,v in message.get("headers",[]) if k.lower() not in
                        {name.lower().encode() for name in SECURITY_HEADERS}]
                    selected=dict(SECURITY_HEADERS)
                    if scope.get("path","").startswith("/app/"):
                        selected["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
                    message = {**message,"headers":headers+[(k.lower().encode(),v.encode()) for k,v in selected.items()]}
                await send(message)
            await app(scope,receive,secure_send)
        except APIError as exc:
            await response({"code":exc.code,"message":str(exc)},exc.status)(scope,receive,send)
        except Exception:
            # Avoid paths, SQL, credentials and stack traces in browser errors.
            if not started:
                await response({"code":"SERVICE_UNAVAILABLE","message":"저장 여부는 요청 ID로 확인하고 자료를 새로 조회하세요."},503)(scope,receive,send)
    return guarded


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner-login",required=True)
    parser.add_argument("--origin",required=True)
    parser.add_argument("--enable-writes",action="store_true")
    parser.add_argument("--port",type=int,default=8765)
    args = parser.parse_args(argv)
    if args.enable_writes:
        parser.error("Financial writes require reviewed server_runtime configuration and --enable-writes")
    import uvicorn
    uvicorn.run(create_app(AccessPolicy(args.owner_login,args.origin),writes_enabled=args.enable_writes),
        host="127.0.0.1",port=args.port,workers=1,proxy_headers=False,access_log=False)


if __name__ == "__main__":
    main()
