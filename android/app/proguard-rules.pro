# Keep kotlinx.serialization generated serializers.
-keepattributes *Annotation*, InnerClasses
-dontnote kotlinx.serialization.AnnotationsKt
-keepclassmembers class kotlinx.serialization.json.** {
    *** Companion;
}
-keepclasseswithmembers class kotlinx.serialization.json.** {
    kotlinx.serialization.KSerializer serializer(...);
}
-keep,includedescriptorclasses class dev.shatrox.robot.data.**$$serializer { *; }
-keepclassmembers class dev.shatrox.robot.data.** {
    *** Companion;
}
-keepclasseswithmembers class dev.shatrox.robot.data.** {
    kotlinx.serialization.KSerializer serializer(...);
}
