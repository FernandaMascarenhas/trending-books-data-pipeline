import json
from typing import Any

import boto3
from botocore.exceptions import ClientError

from trending_books_data_pipeline.common.config import SiloSettings


class SiloStorage:
    def __init__(self, settings: SiloSettings) -> None:
        self._bucket = settings.bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.endpoint_url,
            aws_access_key_id=settings.root_user,
            aws_secret_access_key=settings.root_password.get_secret_value(),
            region_name="us-east-1",
        )

    def ensure_bucket(self) -> None:
        try:
            self._client.head_bucket(Bucket=self._bucket)
        except ClientError as error:
            error_code = error.response.get("Error", {}).get("Code")
            if error_code in ("404", "NoSuchBucket"):
                self._client.create_bucket(Bucket=self._bucket)
            else:
                raise

    def upload_json(self, key: str, data: dict[str, Any] | list[Any]) -> str:
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=payload,
            ContentType="application/json",
        )
        return key

    def download_json(self, key: str) -> Any:
        response = self._client.get_object(Bucket=self._bucket, Key=key)
        raw_bytes = response["Body"].read()
        text = raw_bytes.decode("utf-8")
        return json.loads(text)
