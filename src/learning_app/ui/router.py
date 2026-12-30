"""Coordinate route views, shared chrome, and responsive layout state."""

import flet as ft

from learning_app.ui.app_chrome import AppChrome
from learning_app.ui.app_theme import AppTheme
from learning_app.ui.body_registry import BodyRegistry
from learning_app.ui.chrome_config import SHELL_CHROME
from learning_app.ui.components.word_definition_field import WordDefinitionField
from learning_app.ui.components.word_fields import WordFields
from learning_app.ui.layout_host import (
    build_bottom_inset_shell_body,
    build_deep_body,
    build_shell_body,
    sync_body_column_width,
)
from learning_app.ui.layout_metrics import LayoutMetrics, LayoutMetricsStore
from learning_app.ui.routable_screen import (
    call_apply_layout,
    find_routable_in_active_view,
)
from learning_app.ui.route_paths import (
    HOME_ROUTE,
    IMPORT_EXPORT_ROUTE,
    REVIEW_ROUTE,
    SET_EDIT_ROUTE,
    SET_LEARN_ROUTE,
)
from learning_app.ui.route_registry import (
    DEEP_ROUTES,
    DRAWER_ROUTES,
    KNOWN_ROUTES,
    ROUTE_TO_DRAWER_INDEX,
    BodyWrapperKind,
    LayoutKind,
    RouteDef,
    RouteKind,
    get_route,
)
from learning_app.ui.route_url import route_params, route_path, routes_match
from learning_app.utils.greetings import Greetings


def _sync_open_learning_visits(page: ft.Page) -> None:
    """Drop visit ids whose learn screen is no longer on the stack."""
    import os

    from learning_app.data.repository import retain_open_visits

    names: set[str] = set()
    for view in page.views or []:
        route = view.route or ""
        if route_path(route) != SET_LEARN_ROUTE:
            continue
        file_param = route_params(route).get("file")
        if file_param:
            names.add(os.path.basename(str(file_param)))
    retain_open_visits(names)


def is_current_route(page: ft.Page, route: str) -> bool:
    """Return whether the page's current route path matches a path.

    Query parameters on ``page.route`` are ignored.

    Args:
        page: Page whose current route should be inspected.
        route: Canonical route path to compare.

    Returns:
        ``True`` when the current route path equals ``route``.
    """
    return route_path(page.route) == route


def _sync_shell_body_layout(page: ft.Page):
    metrics = LayoutMetricsStore.get()
    sync_body_column_width(page, metrics.body_width)


def _sync_deep_body_layout(page: ft.Page):
    metrics = LayoutMetricsStore.get()
    sync_body_column_width(page, metrics.form_width)


def _apply_home_flex_layout(page: ft.Page):
    if not BodyRegistry.has_home():
        return
    metrics = LayoutMetricsStore.refresh(page)
    BodyRegistry.get_home().apply_flex_layout(metrics)
    _sync_shell_body_layout(page)


def _apply_routable_layout(
    page: ft.Page,
    metrics: LayoutMetrics,
    *,
    sync: str,
    control_type: type | tuple[type, ...] | None = None,
):
    if sync == "shell":
        _sync_shell_body_layout(page)
    elif sync == "deep":
        _sync_deep_body_layout(page)

    control = find_routable_in_active_view(page, control_type=control_type)
    call_apply_layout(control, metrics)


def _layout_home(_page: ft.Page, _route_def):
    _apply_home_flex_layout(_page)


def _layout_routable_shell(page: ft.Page, route_def, *, control_type=None):
    metrics = LayoutMetricsStore.refresh(page)
    _apply_routable_layout(page, metrics, sync="shell", control_type=control_type)


def _layout_import_export(page: ft.Page, _route_def):
    _layout_routable_shell(page, _route_def)


def _layout_shell(page: ft.Page, route_def):
    _layout_routable_shell(page, route_def, control_type=route_def.shell_layout_control)


def _layout_deep_form(page: ft.Page, _route_def):
    metrics = LayoutMetricsStore.refresh(page)
    _apply_routable_layout(page, metrics, sync="deep")


_LAYOUT_DISPATCH = {
    LayoutKind.HOME: _layout_home,
    LayoutKind.IMPORT_EXPORT: _layout_import_export,
    LayoutKind.SHELL: _layout_shell,
    LayoutKind.DEEP_FORM: _layout_deep_form,
}


def _apply_layout_for_route(page: ft.Page, path: str):
    route_def = get_route(path)
    if route_def is None:
        return
    handler = _LAYOUT_DISPATCH.get(route_def.layout_kind)
    if handler is not None:
        handler(page, route_def)


def _restore_active_view_state(page: ft.Page, full_route: str):
    LayoutMetricsStore.refresh(page)
    _update_drawer_selection(full_route)
    _sync_chrome_for_route(full_route, page)
    _refresh_learn_menu_view(page, full_route)
    _refresh_review_hub_view(page, full_route)
    _refresh_home_tiles(full_route)
    _apply_layout_for_route(page, route_path(full_route))


def _apply_shell_chrome(path: str):
    config = SHELL_CHROME[path]
    appbar = AppChrome.get_appbar()
    appbar.visible = True
    appbar.leading = AppChrome.get_appbar_menu_button() if config.appbar_menu_leading else None
    AppChrome.show_appbar_title(
        Greetings.get_greeting() if config.appbar_title == "__greeting__" else config.appbar_title
    )

    bottom_appbar = AppChrome.get_bottom_appbar()
    bottom_appbar.visible = config.bottom_appbar_visible
    if config.bottom_appbar_visible:
        AppChrome.set_bottom_appbar_height(config.bottom_appbar_height)
        if path != IMPORT_EXPORT_ROUTE:
            AppChrome.get_search_button().visible = config.search_button_visible

    AppChrome.get_floating_action_button().visible = config.fab_visible


def _configure_deep_chrome(page: ft.Page):
    AppChrome.get_appbar().visible = False
    AppChrome.get_bottom_appbar().visible = False
    AppChrome.get_floating_action_button().visible = False


def _sync_chrome_for_route(full_route: str, page: ft.Page):
    path = route_path(full_route)
    if path in SHELL_CHROME:
        _apply_shell_chrome(path)
    else:
        _configure_deep_chrome(page)
    AppTheme.apply_to_page(page)


def _update_drawer_selection(full_route: str):
    path = route_path(full_route)
    AppChrome.get_drawer().selected_index = ROUTE_TO_DRAWER_INDEX.get(path, 0)


def _route_already_active(page: ft.Page, full_route: str) -> bool:
    return bool(page.views) and routes_match(page.views[-1].route, full_route)


def _refresh_learn_menu_view(page: ft.Page, full_route: str):
    if route_path(full_route) != SET_LEARN_ROUTE or not page.views:
        return

    control = find_routable_in_active_view(page, control_type=(WordFields, WordDefinitionField))
    if control is None:
        return

    control.menu_control.refresh_content()
    control.words.refresh()
    if call_apply_layout(control):
        control.update()


def _refresh_home_tiles(full_route: str):
    if route_path(full_route) != HOME_ROUTE or not BodyRegistry.has_home():
        return
    BodyRegistry.get_home().refresh_content()


def _refresh_review_hub_view(page: ft.Page, full_route: str):
    if route_path(full_route) != REVIEW_ROUTE or not page.views:
        return
    from learning_app.ui.screens.review_hub_control import ReviewHubControl

    control = find_routable_in_active_view(page, control_type=ReviewHubControl)
    if control is None:
        return
    control.refresh_content()


def _detach_shared_chrome_from_views(page: ft.Page):
    appbar = AppChrome.get_appbar()
    bottom_appbar = AppChrome.get_bottom_appbar()
    fab = AppChrome.get_floating_action_button()
    drawer = AppChrome.get_drawer()

    for view in page.views:
        if getattr(view, "appbar", None) is appbar:
            view.appbar = None
        if getattr(view, "bottom_appbar", None) is bottom_appbar:
            view.bottom_appbar = None
        if getattr(view, "floating_action_button", None) is fab:
            view.floating_action_button = None
        if getattr(view, "drawer", None) is drawer:
            view.drawer = None


def _build_shell_view(
    page: ft.Page,
    full_route: str,
    controls: list,
    *,
    vertical_alignment: ft.MainAxisAlignment | None = None,
) -> ft.View:
    _apply_shell_chrome(route_path(full_route))
    return ft.View(
        route=full_route,
        controls=controls,
        appbar=AppChrome.get_appbar(),
        bottom_appbar=AppChrome.get_bottom_appbar(),
        floating_action_button=AppChrome.get_floating_action_button(),
        floating_action_button_location=AppChrome.get_floating_action_button_location(),
        drawer=AppChrome.get_drawer(),
        horizontal_alignment=AppChrome.get_horizontal_alignment(),
        vertical_alignment=vertical_alignment or AppChrome.get_vertical_alignment(),
        padding=page.padding,
        bgcolor=AppTheme.current_bgcolor(),
    )


def _build_deep_view(
    page: ft.Page,
    full_route: str,
    controls: list,
    *,
    vertical_alignment: ft.MainAxisAlignment | None = None,
) -> ft.View:
    return ft.View(
        route=full_route,
        controls=controls,
        horizontal_alignment=AppChrome.get_horizontal_alignment(),
        vertical_alignment=vertical_alignment or ft.MainAxisAlignment.START,
        padding=page.padding,
        bgcolor=AppTheme.current_bgcolor(),
    )


def _wrap_shell_body(
    page: ft.Page,
    controls: list[ft.Control],
    _route_def: RouteDef,
) -> ft.Control:
    return build_shell_body(page, *controls)


def _wrap_bottom_inset_shell_body(
    page: ft.Page,
    controls: list[ft.Control],
    _route_def: RouteDef,
) -> ft.Control:
    return build_bottom_inset_shell_body(page, *controls)


def _wrap_deep_body(
    page: ft.Page,
    controls: list[ft.Control],
    route_def: RouteDef,
) -> ft.Control:
    return build_deep_body(
        page,
        *controls,
        content_alignment=route_def.body_content_alignment,
    )


_BODY_WRAPPER_DISPATCH = {
    BodyWrapperKind.SHELL: _wrap_shell_body,
    BodyWrapperKind.BOTTOM_INSET_SHELL: _wrap_bottom_inset_shell_body,
    BodyWrapperKind.DEEP: _wrap_deep_body,
}


def _wrap_route_controls(
    page: ft.Page,
    controls: list[ft.Control],
    route_def: RouteDef,
) -> list[ft.Control]:
    wrapper = _BODY_WRAPPER_DISPATCH[route_def.body_wrapper]
    return [wrapper(page, controls, route_def)]


def _build_route_view(full_route: str, page: ft.Page) -> ft.View:
    path = route_path(full_route)
    params = route_params(full_route)
    route_def = get_route(path)

    if route_def is None:
        return _build_route_view(HOME_ROUTE, page)

    controls = route_def.build_factory(page, params)
    if controls is None:
        fallback = route_def.fallback_path or HOME_ROUTE
        return _build_route_view(fallback, page)

    wrapped_controls = _wrap_route_controls(page, controls, route_def)

    if route_def.kind is RouteKind.DEEP:
        _configure_deep_chrome(page)
        return _build_deep_view(
            page,
            full_route,
            wrapped_controls,
            vertical_alignment=route_def.vertical_alignment,
        )

    return _build_shell_view(
        page,
        full_route,
        wrapped_controls,
        vertical_alignment=route_def.vertical_alignment,
    )


def _resolve_path(path: str) -> str:
    return path if path in KNOWN_ROUTES else HOME_ROUTE


def _normalize_full_route(full_route: str) -> str:
    path = _resolve_path(route_path(full_route))
    if path != route_path(full_route):
        return path
    return full_route


async def reset_to_route(page: ft.Page, full_route: str):
    """Replace the view stack with one normalized route.

    Unknown paths resolve to the home route. The operation rebuilds the target
    view, updates the browser/page route, reapplies the theme, and refreshes the
    page. When a deep-route factory falls back (for example a missing set file
    or a stale create-set edit URL whose CSV already exists), the fallback view
    route is pushed so the URL stays consistent.

    Args:
        page: Page whose view stack should be replaced.
        full_route: Route path with optional encoded query parameters.
    """
    from learning_app.ui.inplace_search import close_inplace_search

    close_inplace_search(page)
    requested_route = _normalize_full_route(full_route)

    LayoutMetricsStore.refresh(page)
    view = _build_route_view(requested_route, page)
    resolved_route = view.route or HOME_ROUTE
    fell_back = not routes_match(resolved_route, requested_route)

    _update_drawer_selection(resolved_route)
    _detach_shared_chrome_from_views(page)
    page.views[:] = [view]
    _sync_open_learning_visits(page)
    await page.push_route(resolved_route)
    AppTheme.apply_to_page(page)
    if fell_back and route_params(requested_route).get("file"):
        _notify_unavailable_set(page, requested_route)
    page.update()


async def reanchor_active_deep_view_on_home(page: ft.Page, edit_route: str) -> None:
    """Replace the stack with a rebuilt Home and a rebuilt edit view.

    Used after the first save of a newly created set so UI Back and system back
    reveal a fresh home catalog instead of the create-set form and a stale tile
    list. Both views are new objects assigned in one update so Flutter's
    navigator is not left with the previous create-set stack under a mutated
    live edit view.

    Args:
        page: Page whose view stack should be rewritten.
        edit_route: Canonical edit route URL (typically ``file`` only, no create
            ``title`` / ``subtitle`` query params).
    """
    from learning_app.ui.inplace_search import close_inplace_search

    close_inplace_search(page)
    LayoutMetricsStore.refresh(page)
    _detach_shared_chrome_from_views(page)

    home = _build_route_view(HOME_ROUTE, page)
    edit = _build_route_view(edit_route, page)
    resolved_edit = edit.route or HOME_ROUTE
    if not routes_match(resolved_edit, edit_route):
        await reset_to_route(page, resolved_edit)
        return

    page.views[:] = [home, edit]
    _sync_open_learning_visits(page)
    _sync_chrome_for_route(resolved_edit, page)
    await page.push_route(resolved_edit)
    AppTheme.apply_to_page(page)
    page.update()


async def push_route_view(page: ft.Page, full_route: str):
    """Push a normalized deep route or reset to a shell route.

    An already-active complete route is not duplicated. Unknown routes and
    registered shell routes are handled as stack replacements. When the deep
    factory falls back (missing ``file``, deleted set CSV, or stale create-set
    edit URL), the stack is reset to the fallback route instead of pushing a
    mismatched URL.

    Args:
        page: Page whose view stack should be updated.
        full_route: Route path with optional encoded query parameters.
    """
    from learning_app.ui.inplace_search import close_inplace_search

    close_inplace_search(page)
    full_route = _normalize_full_route(full_route)
    path = route_path(full_route)

    if path not in DEEP_ROUTES:
        await reset_to_route(page, full_route)
        return

    if _route_already_active(page, full_route):
        AppTheme.apply_to_page(page)
        page.update()
        return

    LayoutMetricsStore.refresh(page)
    view = _build_route_view(full_route, page)
    if not routes_match(view.route, full_route):
        # Factory fell back (missing file, etc.): replace stack and sync URL.
        resolved_route = view.route or HOME_ROUTE
        _update_drawer_selection(resolved_route)
        _detach_shared_chrome_from_views(page)
        page.views[:] = [view]
        _sync_open_learning_visits(page)
        await page.push_route(resolved_route)
        AppTheme.apply_to_page(page)
        if route_params(full_route).get("file"):
            _notify_unavailable_set(page, full_route)
        page.update()
        return

    page.views.append(view)
    await page.push_route(full_route)
    AppTheme.apply_to_page(page)
    page.update()


def _notify_unavailable_set(page: ft.Page, full_route: str) -> None:
    """Show why an edit/learn deep route fell back to home.

    Stale create-set URLs keep ``title`` after the CSV already exists; other
    missing-file cases use the generic "no longer exists" message.
    """
    params = route_params(full_route)
    file_name = params.get("file")
    if (
        file_name
        and params.get("title") is not None
        and route_path(full_route) == SET_EDIT_ROUTE
    ):
        from learning_app.data.app_data import set_file_exists

        if set_file_exists(file_name):
            page.show_dialog(ft.SnackBar(ft.Text("This set already exists.")))
            return

    page.show_dialog(ft.SnackBar(ft.Text("This set no longer exists.")))


def _view_refers_to_set_file(view_route: str | None, file_name: str) -> bool:
    import os

    file_param = route_params(view_route).get("file")
    if not file_param:
        return False
    return os.path.basename(file_param) == os.path.basename(file_name)


def remove_views_for_set_file(page: ft.Page, file_name: str) -> None:
    """Drop stacked views that reference a deleted set and resync the top route.

    Args:
        page: Page whose view stack may contain learn/edit/session views.
        file_name: Set basename or path that was removed.
    """
    if not page.views:
        return

    kept = [view for view in page.views if not _view_refers_to_set_file(view.route, file_name)]
    if len(kept) == len(page.views):
        return

    if not kept:
        page.run_task(reset_to_route, page, HOME_ROUTE)
        return

    page.views[:] = kept
    _sync_open_learning_visits(page)
    top_route = kept[-1].route or HOME_ROUTE
    page.run_task(_resync_after_view_prune, page, top_route)


async def _resync_after_view_prune(page: ft.Page, full_route: str) -> None:
    _restore_active_view_state(page, full_route)
    AppTheme.apply_to_page(page)
    if not routes_match(page.route, full_route):
        await page.push_route(full_route)
    page.update()


async def pop_route_view(page: ft.Page):
    """Remove the active view and restore state for the revealed route.

    When no previous view exists, the page is reset to the home route.

    Args:
        page: Page whose active route view should be removed.
    """
    if len(page.views) <= 1:
        await reset_to_route(page, HOME_ROUTE)
        return

    page.views.pop()
    _sync_open_learning_visits(page)
    top_view = page.views[-1]
    full_route = top_view.route or HOME_ROUTE

    _restore_active_view_state(page, full_route)
    AppTheme.apply_to_page(page)
    await page.push_route(full_route)
    page.update()


async def initialize_routes(page: ft.Page):
    """Initialize a page with the home route.

    Args:
        page: Page whose route stack should be initialized.
    """
    await reset_to_route(page, HOME_ROUTE)


def _index_of_route_in_views(page: ft.Page, full_route: str) -> int | None:
    for index, view in enumerate(page.views):
        if routes_match(view.route, full_route):
            return index
    return None


def handle_route_change(e: ft.RouteChangeEvent):
    """Synchronize or schedule navigation after a Flet route change.

    Active routes are refreshed in place. Routes already present below the top
    of the view stack (typical browser back/forward) pop down to that view
    instead of pushing a duplicate. Drawer routes replace the stack, and new
    deep routes are pushed above the active shell view.

    Args:
        e: Route-change event containing the affected page.
    """
    page = e.page
    full_route = page.route or HOME_ROUTE
    path = _resolve_path(route_path(full_route))

    if _route_already_active(page, full_route):
        _update_drawer_selection(full_route)
        _sync_chrome_for_route(full_route, page)
        _apply_layout_for_route(page, path)
        AppTheme.apply_to_page(page)
        page.update()
        return

    # Browser history moved to a route that is already under the top view.
    existing_index = _index_of_route_in_views(page, full_route)
    if existing_index is not None:
        del page.views[existing_index + 1 :]
        _sync_open_learning_visits(page)
        _restore_active_view_state(page, full_route)
        AppTheme.apply_to_page(page)
        page.update()
        return

    if path in DRAWER_ROUTES:
        page.run_task(reset_to_route, page, full_route)
    elif path in DEEP_ROUTES:
        page.run_task(push_route_view, page, full_route)


def _drop_popped_view(page: ft.Page, e: ft.ViewPopEvent) -> None:
    """Drop the view that Flutter already popped from ``page.views``.

    ``ViewPopEvent.view`` is matched by route. After a stack rewrite the event
    object or route may not match the Python view, so fall back to route
    comparison and finally the current top view.
    """
    if e.view is not None and e.view in page.views:
        page.views.remove(e.view)
        return

    popped_route = getattr(e, "route", None) or getattr(e.view, "route", None)
    if popped_route:
        for view in reversed(page.views):
            if routes_match(view.route, popped_route):
                page.views.remove(view)
                return

    if len(page.views) > 1:
        page.views.pop()


async def handle_view_pop(e: ft.ViewPopEvent):
    """Remove the popped view and restore the route exposed underneath.

    When in-place search is open, close it instead of popping the shell view
    (search is not a route).

    Args:
        e: View-pop event containing the affected page.
    """
    from learning_app.ui.inplace_search import (
        close_inplace_search,
        is_inplace_search_active,
    )

    page = e.page

    if is_inplace_search_active(page):
        close_inplace_search(page)
        return

    _drop_popped_view(page, e)
    _sync_open_learning_visits(page)

    if not page.views:
        await initialize_routes(page)
        return

    top_view = page.views[-1]
    full_route = top_view.route or HOME_ROUTE

    _restore_active_view_state(page, full_route)
    AppTheme.apply_to_page(page)
    await page.push_route(full_route)
    page.update()


def handle_page_resize(e: ft.ControlEvent):
    """Reapply route layout and theme after a page resize.

    Args:
        e: Resize event containing the affected page.
    """
    page = e.page
    _apply_layout_for_route(page, route_path(page.route or HOME_ROUTE))
    from learning_app.ui.inplace_search import sync_inplace_search_layout

    sync_inplace_search_layout(page)
    AppTheme.apply_to_page(page)
