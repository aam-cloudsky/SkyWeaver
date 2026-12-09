import { API_BASE } from '@/core/services/endpoints'

export async function checkBackendHealth() {

    try {

        const response = await fetch(
            `${API_BASE}/health`
        )

        return response.ok

    } catch {

        return false
    }
}