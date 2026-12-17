def create_verified_document(client, collection, document_id, fields):

    url = f"{client.base_url}/{collection}"

    response = client.session.post(
        url,
        params={"documentId": document_id},
        json={"fields": fields},
        timeout=client.timeout,
        allow_redirects=False
    )

    if response.status_code == 409:

        response = client.session.get(
            f"{url}/{document_id}",
            timeout=client.timeout,
            allow_redirects=False
        )

    if response.status_code != 200:
        raise RuntimeError(
            f"FIREBASE_HTTP_{response.status_code}"
        )

    document = response.json()

    expected_name = (
        f"projects/{client.project_id}/"
        f"databases/{client.database_id}/"
        f"documents/{collection}/{document_id}"
    )

    if document.get("name") != expected_name:
        raise RuntimeError("CLOUD_DOCUMENT_MISMATCH")

    if document.get("fields") != fields:
        raise RuntimeError("CLOUD_DATA_MISMATCH")

    return True
