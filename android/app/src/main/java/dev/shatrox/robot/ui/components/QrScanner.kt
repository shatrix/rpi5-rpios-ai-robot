@file:androidx.annotation.OptIn(androidx.camera.core.ExperimentalGetImage::class)

package dev.shatrox.robot.ui.components

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.MultiFormatReader
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.common.HybridBinarizer
import dev.shatrox.robot.ui.theme.TactileAmber
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

@Composable
fun QrScannerDialog(
    onScanned: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        QrScannerView(onScanned = onScanned, onClose = onDismiss)
    }
}

@Composable
private fun QrScannerView(
    onScanned: (String) -> Unit,
    onClose: () -> Unit,
) {
    val context = LocalContext.current
    var hasCameraPermission by remember {
        mutableStateOf(
            ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
                PackageManager.PERMISSION_GRANTED
        )
    }
    val permissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        hasCameraPermission = granted
    }
    LaunchedEffect(Unit) {
        if (!hasCameraPermission) {
            permissionLauncher.launch(Manifest.permission.CAMERA)
        }
    }

    if (!hasCameraPermission) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(MaterialTheme.colorScheme.background)
                .padding(24.dp),
            contentAlignment = Alignment.Center,
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(
                    text = "Camera permission is needed to scan the pairing QR code.",
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.onBackground,
                )
                Button(onClick = { permissionLauncher.launch(Manifest.permission.CAMERA) }) {
                    Text("Allow camera")
                }
                OutlinedButton(onClick = onClose) {
                    Text("Enter code manually")
                }
            }
        }
        return
    }

    val lifecycleOwner = LocalLifecycleOwner.current
    val executor = remember { Executors.newSingleThreadExecutor() }
    val mainExecutor = remember(context) { ContextCompat.getMainExecutor(context) }
    var provider by remember { mutableStateOf<ProcessCameraProvider?>(null) }
    var previewViewState by remember { mutableStateOf<PreviewView?>(null) }
    val scanned = remember { AtomicBoolean(false) }
    val disposed = remember { AtomicBoolean(false) }

    DisposableEffect(Unit) {
        onDispose {
            disposed.set(true)
            try {
                provider?.unbindAll()
            } catch (_: Exception) {
                // ignore
            }
            executor.shutdown()
        }
    }

    LaunchedEffect(previewViewState, lifecycleOwner) {
        val previewView = previewViewState ?: return@LaunchedEffect
        val future = ProcessCameraProvider.getInstance(context)
        future.addListener({
            if (disposed.get()) return@addListener
            val cameraProvider = try {
                future.get()
            } catch (_: Exception) {
                return@addListener
            }
            provider = cameraProvider
            val preview = Preview.Builder().build().also {
                it.setSurfaceProvider(previewView.surfaceProvider)
            }
            val analysis = ImageAnalysis.Builder()
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .build()
            analysis.setAnalyzer(executor) { imageProxy ->
                try {
                    if (!scanned.get() && !disposed.get()) {
                        val result = decodeQr(imageProxy)
                        if (result != null && scanned.compareAndSet(false, true)) {
                            mainExecutor.execute {
                                if (!disposed.get()) {
                                    onScanned(result)
                                }
                            }
                        }
                    }
                } finally {
                    imageProxy.close()
                }
            }
            try {
                cameraProvider.unbindAll()
                cameraProvider.bindToLifecycle(
                    lifecycleOwner,
                    CameraSelector.DEFAULT_BACK_CAMERA,
                    preview,
                    analysis,
                )
            } catch (_: Exception) {
                // Leave preview blank; user can close and type the code.
            }
        }, mainExecutor)
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color.Black),
    ) {
        AndroidView(
            modifier = Modifier.fillMaxSize(),
            factory = { viewContext ->
                PreviewView(viewContext).apply {
                    scaleType = PreviewView.ScaleType.FILL_CENTER
                }.also { created ->
                    previewViewState = created
                }
            },
        )

        // Centered Tactile Amber corner-bracket viewfinder overlay
        Canvas(
            modifier = Modifier
                .align(Alignment.Center)
                .size(230.dp),
        ) {
            val len = 34.dp.toPx()
            val stroke = 3.5.dp.toPx()
            val w = size.width
            val h = size.height
            // Top-left
            drawLine(TactileAmber, Offset(0f, len), Offset(0f, 0f), stroke, StrokeCap.Round)
            drawLine(TactileAmber, Offset(0f, 0f), Offset(len, 0f), stroke, StrokeCap.Round)
            // Top-right
            drawLine(TactileAmber, Offset(w - len, 0f), Offset(w, 0f), stroke, StrokeCap.Round)
            drawLine(TactileAmber, Offset(w, 0f), Offset(w, len), stroke, StrokeCap.Round)
            // Bottom-left
            drawLine(TactileAmber, Offset(0f, h - len), Offset(0f, h), stroke, StrokeCap.Round)
            drawLine(TactileAmber, Offset(0f, h), Offset(len, h), stroke, StrokeCap.Round)
            // Bottom-right
            drawLine(TactileAmber, Offset(w - len, h), Offset(w, h), stroke, StrokeCap.Round)
            drawLine(TactileAmber, Offset(w, h), Offset(w, h - len), stroke, StrokeCap.Round)
        }

        Row(
            modifier = Modifier
                .align(Alignment.TopCenter)
                .fillMaxWidth()
                .background(Color.Black.copy(alpha = 0.55f))
                .padding(16.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = "Scan pairing QR",
                color = Color.White,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold,
            )
            Button(onClick = onClose) {
                Text("Close")
            }
        }
        Column(
            modifier = Modifier
                .align(Alignment.BottomCenter)
                .fillMaxWidth()
                .background(Color.Black.copy(alpha = 0.72f))
                .padding(20.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text(
                text = "Align the QR code shown on Shatrox's display inside the brackets.",
                color = Color.White,
                style = MaterialTheme.typography.bodyMedium,
            )
            Spacer(Modifier.height(4.dp))
            Text(
                text = "Certificate fingerprint is verified and pinned automatically.",
                color = Color(0xFFB5ADA0),
                style = MaterialTheme.typography.bodySmall,
            )
        }
    }
}

private fun decodeQr(imageProxy: ImageProxy): String? {
    val mediaImage = imageProxy.image ?: return null
    val plane = mediaImage.planes.firstOrNull() ?: return null
    val width = mediaImage.width
    val height = mediaImage.height
    if (width <= 0 || height <= 0) return null
    val buffer = plane.buffer
    val rowStride = plane.rowStride
    val pixelStride = plane.pixelStride
    val luminance = ByteArray(width * height)
    try {
        buffer.rewind()
        if (pixelStride == 1) {
            for (row in 0 until height) {
                val rowStart = row * rowStride
                if (rowStart + width > buffer.limit()) break
                buffer.position(rowStart)
                buffer.get(luminance, row * width, width)
            }
        } else {
            for (row in 0 until height) {
                for (col in 0 until width) {
                    val index = row * rowStride + col * pixelStride
                    if (index < buffer.limit()) {
                        luminance[row * width + col] = buffer.get(index)
                    }
                }
            }
        }
    } catch (_: Exception) {
        return null
    }
    return try {
        val source = PlanarYUVLuminanceSource(luminance, width, height, 0, 0, width, height, false)
        val bitmap = BinaryBitmap(HybridBinarizer(source))
        val hints = mapOf(
            DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE),
            DecodeHintType.TRY_HARDER to true,
        )
        MultiFormatReader().decode(bitmap, hints).text
    } catch (_: Exception) {
        null
    }
}
