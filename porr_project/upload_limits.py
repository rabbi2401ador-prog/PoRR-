"""Reject oversized uploads before they are read (SEC-09).

Without this, Django receives the whole request (spooling it to a temp file)
before the form's 25 MB check runs, so a user could fill the server's disk.

* ``UploadSizeLimitMiddleware`` refuses requests whose declared Content-Length
  is over the limit with HTTP 413, before the body is read.
* ``MaxUploadSizeHandler`` is a backstop for requests that do not declare a
  length (or lie about it): it stops the upload as soon as the bytes actually
  received exceed the limit.

Also set the same limit on the web server (IIS ``maxAllowedContentLength`` /
nginx ``client_max_body_size``) so oversized requests never reach Python.
"""
from django.conf import settings
from django.core.files.uploadhandler import FileUploadHandler, StopUpload
from django.shortcuts import render


def max_upload_bytes():
    return getattr(settings, "PORR_MAX_UPLOAD_REQUEST_BYTES", 26 * 1024 * 1024)


class UploadSizeLimitMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method in ("POST", "PUT", "PATCH"):
            try:
                declared = int(request.META.get("CONTENT_LENGTH") or 0)
            except ValueError:
                declared = 0
            if declared > max_upload_bytes():
                return render(request, "upload_too_large.html", {
                    "limit_mb": max_upload_bytes() // (1024 * 1024),
                }, status=413)
        return self.get_response(request)


class MaxUploadSizeHandler(FileUploadHandler):
    """Counts bytes across all files in one request; aborts past the limit."""

    def __init__(self, request=None):
        super().__init__(request)
        self.received = 0

    def receive_data_chunk(self, raw_data, start):
        self.received += len(raw_data)
        if self.received > max_upload_bytes():
            raise StopUpload(connection_reset=True)
        return raw_data

    def file_complete(self, file_size):
        return None  # let the standard handlers build the file object
