"""Адреса раздела «Диск» (SPEC-031)."""
from django.urls import path

from .views import files, folders, links, pages, settings, trash

app_name = "disk"

urlpatterns = [
    path("disk/", pages.index, name="index"),
    path("disk/common/", pages.common, name="common"),
    path("disk/groups/", pages.groups, name="groups"),
    path("disk/group/<int:group_id>/", pages.group, name="group"),
    path("disk/folder/<int:folder_id>/", pages.folder, name="folder"),
    path("disk/folder/create/", folders.create, name="folder_create"),
    path("disk/folder/<int:folder_id>/rename/", folders.rename, name="folder_rename"),
    path("disk/folder/<int:folder_id>/move/", folders.move, name="folder_move"),
    path("disk/folder/<int:folder_id>/delete/", folders.trash, name="folder_delete"),
    path("disk/folder/<int:folder_id>/restore/", folders.restore, name="folder_restore"),
    path("disk/folder/<int:folder_id>/destroy/", folders.destroy, name="folder_destroy"),
    path("disk/folder/<int:folder_id>/upload/", files.upload, name="upload"),
    path("disk/files/upload/", files.upload, name="upload_root"),
    path("disk/file/<int:file_id>/", pages.file_card, name="file"),
    path("disk/file/<int:file_id>/download/", files.download, name="download"),
    path("disk/file/<int:file_id>/upload-version/", files.upload_version, name="upload_version"),
    path("disk/file/<int:file_id>/versions/<int:number>/download/", files.version_download,
         name="version_download"),
    path("disk/file/<int:file_id>/versions/<int:number>/restore/", files.restore_version,
         name="version_restore"),
    path("disk/file/<int:file_id>/versions/<int:number>/delete/", files.delete_version,
         name="version_delete"),
    path("disk/file/<int:file_id>/delete/", files.trash, name="file_delete"),
    path("disk/file/<int:file_id>/restore/", files.restore, name="file_restore"),
    path("disk/file/<int:file_id>/destroy/", files.destroy, name="file_destroy"),
    path("disk/trash/", trash.page, name="trash"),
    path("disk/trash/empty/", trash.empty, name="trash_empty"),
    path("disk/settings/", settings.page, name="settings"),
    path("disk/file/<int:file_id>/link/", links.create, name="file_link"),
    path("disk/folder/<int:folder_id>/link/", links.create, name="folder_link"),
    path("disk/links/<int:link_id>/revoke/", links.revoke, name="link_revoke"),
    path("d/", links.public_open_page, name="public_open_page"),
    path("d/open/", links.public_open, name="public_open"),
    path("d/view/", links.public_view, name="public_view"),
    path("d/file/<int:file_id>/download/", links.public_download, name="public_download"),
]