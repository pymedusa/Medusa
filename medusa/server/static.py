"""Native Starlette static mounts and FastAPI page-shell routes."""
import os

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse

from medusa import app
from medusa.server.security import require_browser_session

from starlette.staticfiles import StaticFiles


class OptionalStaticFiles(StaticFiles):
    """Serve optional cache and theme directories that can appear at runtime."""

    async def check_config(self):
        """Allow absent directories; Starlette returns 404 for missing files."""

    def change_directory(self, old_root, new_root):
        """Update a theme mount without replacing its route."""
        if self.directory and self.directory.startswith(old_root + os.sep):
            self.directory = new_root + self.directory[len(old_root):]
            self.all_directories = self.get_directories(self.directory, self.packages)


def mount_static(application, base, video_root):
    """Register static directories before the legacy page fallback."""
    paths = {
        '/images': os.path.join(app.THEME_DATA_ROOT, 'assets', 'img'),
        '/cache/images': os.path.join(app.CACHE_DIR, 'images'),
        '/css': os.path.join(app.THEME_DATA_ROOT, 'assets', 'css'),
        '/js': os.path.join(app.THEME_DATA_ROOT, 'assets', 'js'),
        '/fonts': os.path.join(app.THEME_DATA_ROOT, 'assets', 'fonts'),
        '/videos': video_root,
        '/vue/dist': os.path.join(app.THEME_DATA_ROOT, 'vue'),
    }
    application.state.static_file_handlers = []
    for path, directory in paths.items():
        files = OptionalStaticFiles(directory=directory, check_dir=False)
        application.state.static_file_handlers.append(files)
        application.mount(base + path, files)

    @application.get(base + '/favicon.ico', include_in_schema=False)
    def favicon():
        path = os.path.join(app.THEME_DATA_ROOT, 'assets', 'img', 'ico', 'favicon.ico')
        if not os.path.isfile(path):
            raise HTTPException(404)
        return FileResponse(path)

    @application.get(base + '/vue', dependencies=[Depends(require_browser_session)], include_in_schema=False)
    @application.get(base + '/vue/{path:path}', dependencies=[Depends(require_browser_session)], include_in_schema=False)
    def shell():
        path = os.path.join(app.THEME_DATA_ROOT, 'index.html')
        if not os.path.isfile(path):
            raise HTTPException(404)
        return FileResponse(path)
