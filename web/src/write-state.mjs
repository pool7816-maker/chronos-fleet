// Backup freshness gates NEW saves; receipt lookup and exact retries remain available.
export function writeState(connected, health, capability) {
  const canRetry=!!(connected && health?.writes_enabled===true && capability?.record_receipts_available===true && capability?.writer_available===true);
  const canSave=!!(canRetry && health?.write_admission?.allowed===true);
  const message=!connected?'서버 연결을 확인하세요. 새 저장은 보류됩니다.':
    !canRetry?'운영 기록 연결 준비 중입니다. 입력 내용을 확인할 수 있습니다.':
    health?.write_admission?.message || '백업 확인 장치를 확인할 때까지 새 기록을 보류합니다.';
  return {canSave,canRetry,message};
}
