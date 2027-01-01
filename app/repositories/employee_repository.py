from uuid import UUID

from botocore.exceptions import BotoCoreError, ClientError

from app.configure.config import settings
from app.exceptions import EmployeeStoreError


async def employee_profile(db, employee_id: UUID) -> dict | None:
    try:
        table = await db.Table(settings.DYNAMODB_TABLE_EMPLOYEE)
        result = await table.get_item(
            Key={"PK": f"EMPLOYEE#{employee_id}", "SK": "PROFILE"}, ConsistentRead=True
        )
        return result.get("Item")
    except (ClientError, BotoCoreError, TimeoutError) as exc:
        raise EmployeeStoreError from exc
