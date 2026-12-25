package dev.shatrox.robot.data

import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.ResponseBody
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Query

@OptIn(ExperimentalSerializationApi::class)
val AppJson: Json = Json {
    ignoreUnknownKeys = true
    explicitNulls = false
    coerceInputValues = true
}

val AppJsonMediaType = "application/json".toMediaType()

interface RobotApi {
    @GET("api/v1/health")
    suspend fun health(): HealthResponse

    @POST("api/v1/pair/request")
    suspend fun pairRequest(@Body request: PairRequestBody): PairRequestResponse

    @POST("api/v1/pair")
    suspend fun pairComplete(@Body request: PairCompleteRequest): PairCompleteResponse

    @POST("api/v1/pair/self")
    suspend fun pairSelf(): PairSelfResponse

    @GET("api/v1/info")
    suspend fun info(): RobotInfo

    @GET("api/v1/live")
    suspend fun live(): LiveResponse

    @GET("api/v1/diagnostics")
    suspend fun diagnostics(@Query("checks") checks: String? = null): DiagnosticsResponse

    @POST("api/v1/diagnostics/full")
    suspend fun fullDiagnostics(): DiagnosticsResponse

    @GET("api/v1/camera/latest")
    suspend fun latestPhoto(): Response<ResponseBody>

    @POST("api/v1/control/motion")
    suspend fun motion(@Body request: MotionRequest): ActionResponse

    @POST("api/v1/control/stop")
    suspend fun stop(): ActionResponse

    @POST("api/v1/control/explore")
    suspend fun explore(@Body request: ExploreRequest): ActionResponse

    @POST("api/v1/control/obstacle-behavior")
    suspend fun obstacleBehavior(@Body request: ObstacleBehaviorRequest): ActionResponse

    @POST("api/v1/control/volume")
    suspend fun volume(@Body request: VolumeRequest): ActionResponse

    @POST("api/v1/control/camera")
    suspend fun captureCamera(): ActionResponse

    @POST("api/v1/control/assistant")
    suspend fun assistant(@Body request: AssistantRequest): ActionResponse

    @POST("api/v1/control/reset")
    suspend fun reset(): ActionResponse

    @POST("api/v1/control/listen")
    suspend fun listen(@Body request: ListenRequest): ActionResponse

    @POST("api/v1/system/power")
    suspend fun power(@Body request: PowerRequest): ActionResponse
}
